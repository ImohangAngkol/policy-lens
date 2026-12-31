"""Prepare labelled splits, provenance, exclusions and a separate C3PA review file."""
import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.topics import normalize, CUES, TOKEN

SPLITS = ("train", "validation", "test")
TASKS = ("terms", "privacy")


def lines(path):
    with path.open(encoding="utf-8-sig") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def write_rows(path, rows):
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def fingerprint(text):
    return " ".join(TOKEN.findall(text.lower()))


def load_sources(base):
    for split in SPLITS:
        for row in lines(base / f"UNFAIR-ToS-{split}.jsonl"):
            assert row["split"] == split and len(row["labels"]) == len(row["label_names"])
            yield dict(id=f"tos:{split}:{row['source_row_zero_based']}", task="terms",
                       split=split, text=normalize(row["text"]), labels=sorted(set(row["label_names"])))
    segments = list(lines(base / "OPP-115-segments.jsonl"))
    docs = sorted({r["document"] for r in segments},
                  key=lambda d: sha256(("policy-lens-v1/" + d).encode()).digest())
    n = round(.15 * len(docs))
    split_by_doc = {d: "test" if i < n else "validation" if i < 2*n else "train"
                    for i, d in enumerate(docs)}
    for row in segments:
        voters = defaultdict(set)
        for a in row["annotations"]:
            if a["annotator_id"]:
                voters[a["category"]].add(a["annotator_id"])
        doc = row["document"]
        yield dict(id=f"opp:{doc}:{row['segment_id']}", task="privacy", document=doc,
                   split=split_by_doc[doc], text=normalize(row["segment_markup"]),
                   labels=sorted(k for k, v in voters.items() if len(v) >= 2),
                   votes={k: len(v) for k, v in sorted(voters.items())})


def shingles(key):
    words = key.split()
    return {" ".join(words[i:i+5]) for i in range(len(words)-4)}


def prepare(corpus, out):
    corpus, out = corpus.resolve(), out.resolve()
    if out.is_relative_to(corpus) or corpus.is_relative_to(out):
        raise ValueError("Choose a separate output directory outside the source collection.")
    base = corpus / "Browse"
    dest = out / "clean"
    dest.mkdir(parents=True, exist_ok=True)
    raw = list(load_sources(base))
    assert len({r["id"] for r in raw}) == len(raw)
    assert all(set(r["labels"]) <= set(CUES) | {"Other"} for r in raw)
    rejects, kept, seen, lengths = [], [], {}, {}
    index = defaultdict(list)

    def drop(r, reason, match=None):
        rejects.append({k: r[k] for k in ("id", "split", "task", "labels")}
                       | {"reason": reason, "match": match})

    for split in SPLITS:
        groups = defaultdict(list)
        for r in raw:
            if r["split"] != split:
                continue
            key = fingerprint(r["text"])
            if not key:
                drop(r, "empty")
            elif r["task"] == "privacy" and not r["labels"]:
                drop(r, "no_consensus")
            else:
                groups[key].append(r)
        accepted = []
        for key, group in groups.items():
            if key in seen:
                for r in group:
                    drop(r, "exact_across_splits", seen[key])
                continue
            if len({(r["task"], tuple(r["labels"])) for r in group}) > 1:
                for r in group:
                    drop(r, "conflicting_annotations")
                continue
            grams = shingles(key)
            overlap = Counter(i for g in grams for i in index.get(g, ()))
            match = next((i for i in sorted(overlap)
                          if 5 * overlap[i] >= 4 * (len(grams) + lengths[i] - overlap[i])), None)
            if match:
                for r in group:
                    drop(r, "similar_across_splits", match)
                continue
            first = group[0]
            accepted.append((key, first, grams))
            for r in group[1:]:
                drop(r, "exact_within_split", first["id"])
        # Index only completed splits. No decisions about training depend on held-out labels.
        for key, r, grams in accepted:
            kept.append(r)
            seen[key] = r["id"]
            lengths[r["id"]] = len(grams)
            for g in grams:
                index[g].append(r["id"])
        write_rows(dest / f"{split}.jsonl", (r for _, r, _ in accepted))
    write_rows(dest / "exclusions.jsonl", rejects)
    assert len(raw) == len(kept) + len(rejects)
    assert len(seen) == len(kept)
    docs = [{r["document"] for r in kept if r["task"] == "privacy" and r["split"] == s} for s in SPLITS]
    assert sum(map(len, docs)) == len(set.union(*docs))
    report = {"input":len(raw), "kept":len(kept), "excluded":len(rejects),
              "exclusion_reasons":dict(Counter(r["reason"] for r in rejects)),
              "splits":{s: {t: sum(r["split"] == s and r["task"] == t for r in kept)
                            for t in TASKS} for s in SPLITS},
              "privacy_doc_counts":dict(zip(SPLITS, map(len, docs))),
              "input_sha256":{p.name:sha256(p.read_bytes()).hexdigest() for p in sorted(base.glob("*.jsonl"))}}
    spans, skipped, count = {}, [], 0
    for row in lines(base / "C3PA-annotations.jsonl"):
        count += 1
        item = row["raw"]
        text = normalize(item.get("Text") or "")
        ref = [row["file"], row["annotation_number"], item.get("RANumb"), item.get("Label")]
        if not text:
            skipped.append(ref)
            continue
        # Keep punctuation here. It can change the meaning of short financial/disclosure spans.
        span = spans.setdefault(text.casefold(), {"text":text, "sources":[]})
        span["sources"].append(ref)
    write_rows(dest / "C3PA-reference.jsonl", spans.values())
    write_rows(dest / "C3PA-empty.jsonl", skipped)
    report["c3pa_reference"] = {"input":count, "spans":len(spans), "empty":len(skipped)}
    assert count == sum(len(r["sources"]) for r in spans.values()) + len(skipped)
    with (corpus / "Research/sources.csv").open(encoding="utf-8-sig") as f:
        sources = list(csv.DictReader(f))
    with (out / "source_scope.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, ["title", "use", "source_url", "rights_and_limits"])
        writer.writeheader()
        for r in sources:
            use = {"OPP-115":"labelled privacy segments", "UNFAIR-ToS · LexGLUE":"labelled terms",
                   "C3PA":"separate cleaned reference", "Longitudinal corpus":"separate historical cleaning job"}
            writer.writerow({k:r[k] for k in ("title", "source_url", "rights_and_limits")}
                            | {"use":use.get(r["title"], "reserved / outside this experiment")})
    (dest / "audit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--corpus", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    print(json.dumps(prepare(args.corpus, args.out), indent=2))
