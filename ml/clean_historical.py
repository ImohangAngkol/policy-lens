"""Prepare longitudinal policy texts for separate, unlabelled inspection.

Python 3.14+, standard library only. Never extracts a site or follows a link.
Run from the workspace with explicit --corpus and --out directory arguments.
"""
import argparse
import csv
import gzip
import hashlib
import io
import json
import re
import unicodedata
import zipfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from html.parser import HTMLParser
from pathlib import Path


MAIL = re.compile(r"(?i)(?<![\w.+%-])[\w.+%-]{1,80}@(?:[\w-]{1,64}\.){1,10}[a-z]{2,24}\b")
LINK = re.compile(r"""(?i)(?:https?://|ftp://|www\.)[^\s<>"']+""")
PHONE = re.compile(
    r"(?<![\w$€₱¥£.,])(?:"
    r"(?:\+?1[-. ]?)?(?:\(\d{3}\)|\d{3})[-. ]?\d{3}[-. ]?\d{4}"
    r"|\+\d(?:[ .()-]{0,3}\d){7,14}"
    r"|0?9\d{2}[ .-]\d{3}[ .-]\d{4}"
    r"|09\d{9})(?!\w|\.\d)"
)
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u200b\u2060\ufeff]")
SPACES = re.compile(r"[^\S\n]+")
BREAK = re.compile(r" *\n(?: *\n)* *")
MARKUP = re.compile(r"(?i)<(?:script|style|html|body|div|br|li|span|a|p|head)(?=[\s>/])")
ENGLISH = re.compile(r"\b(?:this|your|and|we|with|you|our|the|privacy|policy|of|will|information|may|to|from|for|personal|not)\b")
ARCHIVE = None


class PlainText(HTMLParser):
    """Discard script, style and hidden template contents without rendering."""
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "template", "head", "noscript"}:
            self.hidden.append(tag)
        elif tag in {"p", "div", "br", "li", "h1", "h2", "h3", "tr"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if self.hidden and tag == self.hidden[-1]:
            self.hidden.pop()

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def normalize(text, counts):
    text = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    if MARKUP.search(text):
        parser = PlainText()
        parser.feed(text)
        parser.close()
        text = " ".join(parser.parts)
        counts["markup_documents"] += 1
    text = CONTROL.sub(" ", text)
    if "@" in text:
        text, n = MAIL.subn("[email]", text)
        counts["email"] += n
    if "://" in text or "www." in text.lower():
        def replace_link(m):
            url = m.group()
            return "[url]" + url[len(url.rstrip(".,;:!?)]")):]
        text, n = LINK.subn(replace_link, text)
        counts["url"] += n
    text, n = PHONE.subn("[phone]", text)
    counts["phone"] += n
    return BREAK.sub("\n", SPACES.sub(" ", text)).strip()


def open_archive(path):
    global ARCHIVE
    ARCHIVE = zipfile.ZipFile(path)


def process(name):
    counts = Counter()
    with ARCHIVE.open(name) as fh:
        data = fh.read(4_000_001)
    if len(data) > 4_000_000:
        return "size_limit", "", counts
    if b"\x00" in data or data.startswith((b"%PDF-", b"PK\x03\x04", b"\x89PNG")):
        return "binary", "", counts
    try:
        original = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return "decoding_error", "", counts
    try:
        text = normalize(original, counts)
    except (ValueError, AssertionError, RecursionError):
        return "malformed_markup", "", counts
    if not text:
        return "empty", "", counts
    if len(text) < 80 or not any(c.isalpha() for c in text):
        return "too_short_or_no_letters", "", counts
    return "candidate", text, counts


def metadata(path):
    records, domains = {}, {}
    with zipfile.ZipFile(path) as z, z.open("policy-metadata.csv") as fh:
        rows = csv.reader(io.TextIOWrapper(fh, encoding="utf-8-sig", newline=""))
        head = next(rows)
        h, y, u = [head.index(k) for k in ("hash", "year", "uri")]
        for row in rows:
            info = records.setdefault(row[h], [9999, 0, set(), 0])
            if row[y].isdigit():
                yr = int(row[y])
                info[0], info[1] = min(info[0], yr), max(info[1], yr)
            host = row[u].lower().strip().removeprefix("www.").split("/")[0]
            if host:
                if host not in domains:
                    domains[host] = hashlib.sha256(host.encode()).hexdigest()[:20]
                info[2].add(domains[host])
            info[3] += 1
    return records


def emit(stream, obj):
    stream.write((json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n").encode())


def clean(corpus, out, workers):
    source = corpus / "Research" / "Longitudinal"
    archive = source / "policy-texts.zip"
    index = metadata(source / "policy-metadata.zip")
    with zipfile.ZipFile(archive) as z:
        names = sorted(item.filename for item in z.infolist() if not item.is_dir() and item.filename.endswith(".txt"))
    if len(set(names)) != len(names):
        raise ValueError("Repeated ZIP paths")
    out.mkdir(parents=True, exist_ok=True)
    totals, actions = Counter(), Counter()
    canonical = {}
    english_count = sampled = missing_meta = 0
    print("Loaded archive metadata, processing", len(names), "policy versions.", flush=True)
    with (
        ProcessPoolExecutor(max_workers=workers, initializer=open_archive, initargs=(archive,)) as pool,
        gzip.GzipFile(out / "historical.jsonl.gz", "wb", compresslevel=2, mtime=0) as all_rows,
        gzip.GzipFile(out / "inspection.jsonl.gz", "wb", compresslevel=2, mtime=0) as sample,
        gzip.GzipFile(out / "lineage.jsonl.gz", "wb", compresslevel=2, mtime=0) as lineage,
    ):
        for i, (status, text, counts) in enumerate(pool.map(process, names, chunksize=12, buffersize=workers * 2)):
            actions.update(counts)
            name = names[i]
            key = Path(name).stem
            start, end, groups, versions = index.get(key, (9999, 0, set(), 0))
            missing_meta += int(not versions)
            row = dict(source_id=key, first_year=start if start != 9999 else None, last_year=end or None,
                       site_ids=sorted(groups), metadata_rows=versions)
            if status == "candidate":
                digest = hashlib.sha256(text.encode()).hexdigest()
                if digest in canonical:
                    status = "duplicate"
                    row["canonical_source_id"] = canonical[digest]
                else:
                    status = "kept"
                    canonical[digest] = key
                    en = len(set(ENGLISH.findall(text[:2500].lower()))) >= 7
                    english_count += int(en)
                    cleaned = {**row, "text_sha256": digest, "english_hint": en, "text": text}
                    emit(all_rows, cleaned)
                    if en and sampled < 3000:
                        emit(sample, cleaned)
                        sampled += 1
            totals[status] += 1
            emit(lineage, {**row, "source_member": name, "status": status})
            if (i + 1) % 10000 == 0:
                print("Read", i + 1, flush=True)
    audit = {
        "corpus": "Longitudinal corpus of privacy policies",
        "source": "https://zenodo.org/records/7426577",
        "files": ["Research/Longitudinal/policy-texts.zip", "Research/Longitudinal/policy-metadata.zip"],
        "use": "Unlabelled inspection only. No violation labels. Keep out of training and held-out benchmarks.",
        "source_documents": len(names), "status_counts": dict(totals),
        "metadata_unmatched": missing_meta, "english_hint_kept": english_count, "inspection_subset": sampled,
        "transformations_on_candidates": dict(actions),
        "method": [
            "Read TXT in source path order. Reject binary, invalid UTF-8, malformed markup, empty, under 80 characters, no letters, or over 4 MB.",
            "Normalize NFC, markup, controls and whitespace. Replace likely email, URL and phone strings. These heuristics can miss contacts or match other numbers. This is not anonymization.",
            "Deduplicate exact transformed text by SHA-256, retaining the first member. Lineage includes all original identifiers and links duplicates to their retained record.",
            "Years are metadata observation ranges. Site IDs are truncated hashes of source hosts, not organizational identities. Versions and near duplicates remain.",
            "The inspection file repeats the first 3,000 kept texts with seven distinct common English words in their initial 2,500 characters. This is only a language hint.",
            "Do not publish or train on the collection without reviewing applicable source conditions, redactions, overlap and permitted purposes."
        ]
    }
    (out / "audit.json").write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    print(totals, actions, "Inspection subset", sampled)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=4)
    args = parser.parse_args()
    clean(args.corpus, args.out, args.workers)
