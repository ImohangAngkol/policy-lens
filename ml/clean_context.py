"""Prepare the separate Policy Lens reference tables with Python's standard library.

Run from the repository using
python ml/clean_context.py --corpus <PolicyLens-Corpus> --out <PolicyLens-ML/clean/context>
Every output follows its source path. Source records count from one excluding the header.
"""
from __future__ import annotations

import argparse
import csv
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlsplit

FOLDERS = ("PH-official", "PH-policies", "Global-incidents", "Browse")
SKIP = {"inventory.csv", "manifest.csv"}
WA_TYPES = "US_WA_report_information_types"
CNIL = "FR_CNIL_breach_notifications"
DATE_COLS = {"listing_date_iso", "decision_date", "decision_date_or_hint",
             "document_date_hint", "datesubmitted", "dateaware", "datestart", "dateend"}
UNIT = {
    "npc_guidance": "guidance_link", "npc_opinions": "advisory_opinion_listing",
    "npc_notification_counts": "quarterly_notification_statistic",
    "npc_proceedings": "proceeding_listing", "ph_case_notes": "case_note",
    "ph_law_review_map": "review_question", "ph_annotation_starter": "worksheet_row",
    "ph_policy_index": "checked_link", "ph_policy_leads_unverified": "unverified_link",
    "EU_EDPB_final_decisions": "decision_index", "SG_PDPC_decision_index": "heading_index",
    "US_WA_reports": "notification", WA_TYPES: "notification_information_type",
    CNIL: "anonymous_notification", "Decision-comparison": "selected_case_subset",
    "Global-law-text-links": "law_text_link", "Law-questions": "review_question",
    "PH-law-text-index": "historical_law_reference", "PH-MAPS-historical-hosts": "historical_host",
}
UNITS_BY_PREFIX = {"CA_federal_privacy_": "institution_year", "AU_OAIC_": "aggregate_table_cell",
                   "IE_DPC_": "annual_notification_statistic", "FR_CNIL_fine": "annual_amount_eur",
                   "FR_CNIL_sanctions": "annual_sanction_statistic"}
# Only group explicitly reported dispositions. Other labels stay in the source columns.
STAGE = {
    "NPC finding at decision stage": "npc_finding_at_decision",
    "NPC finding on reconsideration": "npc_finding_on_reconsideration",
    "Administrative fine": "administrative_fine", "No violation": "no_violation",
    "dismissed": "dismissed", "Dismissal/Rejection of the case": "dismissed_or_rejected",
    "Amicable settlement": "settlement", "No sanction": "no_sanction",
    "matter closed": "closed", "issue-specific finding": "limited_to_issue",
    "prosecution recommendation": "recommendation",
}
EXTRA = ["context_unit", "outcome_group", "source_records", "quality_flags"]


def normalize(value):
    text = unicodedata.normalize("NFC", value)
    return " ".join(text.replace("\ufeff", "").split())


def validate(row, name):
    """Flag questionable values without silently repairing events or filling dates."""
    flags = set()
    for key, value in row.items():
        if not value:
            continue
        if key in DATE_COLS:
            try:
                date = datetime.fromisoformat(value)
                if "T" in value and date.time() == datetime.min.time() and not date.tzinfo:
                    row[key] = date.date().isoformat()
            except ValueError:
                flags.add("unparsed_date:" + key)
        if key.endswith("_url") or key in {"url_hint", "source_page", "primary_source", "verified_destination"}:
            try:
                url = urlsplit(value)
                if url.scheme not in ("http", "https") or not url.hostname or " " in value:
                    flags.add("review_url:" + key)
            except ValueError:
                flags.add("review_url:" + key)
        if value[0] in ("=", "@", "+", "-") and not re.fullmatch(r"[+-]?\d+(\.\d+)?", value):
            row[key] = "'" + value
            flags.add("escaped_formula:" + key)
        if key.startswith("days") and re.fullmatch(r"-\d+", value):
            flags.add("review_negative_interval:" + key)
    for start, end in (("datestart", "dateend"), ("dateaware", "datesubmitted")):
        if row.get(start) and row.get(end):
            try:
                if datetime.fromisoformat(row[start]) > datetime.fromisoformat(row[end]):
                    flags.add(end + "_before_" + start)
            except (ValueError, TypeError):
                flags.add("date_range_unchecked")
    if name == "npc_notification_counts":
        values = [row.get(k, "") for k in ("notifications_acted_on", "government", "private_sector")]
        if not all(v.isdecimal() for v in values) or int(values[0]) != int(values[1]) + int(values[2]):
            flags.add("review_sector_total")
    if name == CNIL:
        try:
            datetime.strptime(next(iter(row.values())), "%Y-%m")
        except ValueError:
            flags.add("review_year_month")
    return flags


def clean_file(source, destination):
    name = source.stem
    unit = UNIT.get(name) or next((v for k, v in UNITS_BY_PREFIX.items() if name.startswith(k)), "other_reference")
    with source.open("rb") as f:
        source_hash = hashlib.file_digest(f, "sha256").hexdigest()
    blanks, issues, stages = Counter(), Counter(), Counter()
    seen, output = {}, []
    repeats = changed = total = 0
    with source.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, strict=True)
        original = next(reader)
        fields = [normalize(x) for x in original]
        if not all(fields) or len(set(fields + EXTRA)) != len(fields + EXTRA):
            raise ValueError(f"Ambiguous headers in {source}")
        for line, values in enumerate(reader, 1):
            if len(values) != len(fields):
                raise ValueError(f"Wrong column count in {source}, record {line}")
            total += 1
            row = dict(zip(fields, map(normalize, values)))
            flags = validate(row, name)
            changed += sum(a != b for a, b in zip(values, row.values()))
            signature = tuple(row.values())
            if signature in seen:
                repeats += 1
                # The anonymous CNIL export has no event key. Multiple identical
                # public attributes may represent genuinely different notifications.
                if name == WA_TYPES and row.get("id") and row.get("informationtype"):
                    output[seen[signature]]["source_records"] += "|" + str(line)
                    continue
                flags.add("repeated_values_retained")
            else:
                seen[signature] = len(output)
            stage = row.get("stage") or row.get("recorded_outcome_or_stage") or row.get("outcome")
            outcome = STAGE.get(stage, "review_source") if stage else ""
            blanks.update(k for k, v in row.items() if not v)
            issues.update(sorted(flags))
            if outcome:
                stages[outcome] += 1
            row.update(context_unit=unit, outcome_group=outcome, source_records=str(line),
                       quality_flags="|".join(sorted(flags)))
            output.append(row)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields + EXTRA)
        writer.writeheader()
        writer.writerows(output)
    return {"unit": unit, "source_sha256": source_hash, "input_rows": total, "output_rows": len(output),
            "headers_normalized": sum(a != b for a, b in zip(original, fields)),
            "cells_normalized": changed, "identical_rows_after_normalization": repeats,
            "duplicates_combined": total - len(output), "empty_output_cells": dict(blanks),
            "output_flags": dict(issues), "outcomes": dict(stages)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    corpus, out = args.corpus.resolve(), args.out.resolve()
    if out.is_relative_to(corpus) or corpus.is_relative_to(out):
        parser.error("Use a separate output directory outside the source collection.")
    files = {}
    for folder in FOLDERS:
        sources = sorted(x for x in (corpus / folder).glob("*.csv") if x.name not in SKIP)
        if not sources:
            parser.error(f"No context CSV files in {corpus / folder}")
        for source in sources:
            rel = source.relative_to(corpus)
            files[rel.as_posix()] = clean_file(source, out / rel)
    totals = {k: sum(r[k] for r in files.values()) for k in
              ("input_rows", "output_rows", "duplicates_combined", "identical_rows_after_normalization",
               "cells_normalized", "headers_normalized")}
    report = {
        "usage": "Context and source auditing only. Excluded from training, labeling and model metrics.",
        "units": "Counts refer to rows, not unique cases, confirmed violations or individuals.",
        "source_records": "One-based data records excluding headers. A pipe separates merged source records.",
        "normalization": "NFC, whitespace and BOM normalization, timezone-free midnight event dates to ISO dates. No imputation. Refer to originals for exact source text and relative paths.",
        "duplication": "Only identical WA report-information-type rows with populated ID and type are merged. Equal anonymous observations and distinct stages stay separate.",
        "outcomes": "Grouping of explicit source labels only. No sanction and no violation are distinct. Review other stages, headings and procedural history manually.",
        "overlaps": ["Decision-comparison is a selection from EDPB and Philippine case notes.",
                     "The annotation worksheet reuses Philippine policy links.",
                     "Do not sum different periods, cells, parent totals and their components."],
        "file_count": len(files), "totals": totals, "files": files,
    }
    (out / "quality.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(files)} context tables", json.dumps(totals))


if __name__ == "__main__":
    main()
