"""Compare fictional PLSS targets to saved check_scans output. Local files only."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def readable(values):
    return " | ".join("Unknown" if x is None else str(x) for x in values) or "No finding"


def evaluate(targets, runs):
    answers = {"example_" + item["id"]:item for item in targets}
    if len(answers) != len(targets):
        raise ValueError("Repeated target ID")
    seen = set()
    for r in runs:
        key = (r["mode"], r["case"], r["ml_enabled"])
        if key in seen:
            raise ValueError("Repeated result. Compare one run at a time.")
        seen.add(key)
        ref = answers[r["case"]]
        if r["text"] != ref["text"]:
            raise ValueError(f"Passage mismatch for {key}")
        expected = ref["expected"]["findings"]
        observed = r.get("findings", [])
        if any(r["text"][f["quote_start"]:f["quote_end"]] != f["quote"] for f in observed):
            raise ValueError(f"Quote mismatch for {key}")
        keys = ("I", "E", "UC", "R")
        def vector(metrics):
            return tuple(metrics[k]["points"] for k in keys)
        wanted = Counter((f["category"], score, vector(f))
                         for f, score in zip(expected, ref["expected_scores"], strict=True))
        got = Counter((f["category"], f["score"], vector(f["metrics"])) for f in observed)
        expected_cats = [f["category"] for f in expected]
        categories = [f["category"] for f in observed]
        good = r["status"] == 200
        yield dict(mode=r["mode"], example=r["case"], guided=r["ml_enabled"], status=r["status"],
                   expected_categories=readable(expected_cats), actual_categories=readable(categories),
                   expected_scores=readable(ref["expected_scores"]),
                   actual_scores=readable(f["score"] for f in observed),
                   matched_targets=sum((wanted & got).values()) if good else 0,
                   target_count=len(expected),
                   exact_categories=good and Counter(categories) == Counter(expected_cats),
                   exact_vectors=good and got == wanted,
                   unmatched_quotes=r.get("discarded", 0), finding_limit=r.get("limit", False))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--examples", required=True, type=Path)
    p.add_argument("--runs", required=True, type=Path, nargs="+")
    p.add_argument("--out", required=True, type=Path)
    args = p.parse_args()
    results = list(evaluate(load(args.examples), [r for path in args.runs for r in load(path)]))
    with args.out.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)
    for mode, guided in sorted({(r["mode"], r["guided"]) for r in results}):
        subset = [r for r in results if r["mode"] == mode and r["guided"] == guided]
        print(mode, "ML", guided, "passage matches", sum(r["exact_vectors"] for r in subset), "/", len(subset),
              "matched targets", sum(r["matched_targets"] for r in subset), "/", sum(r["target_count"] for r in subset))
