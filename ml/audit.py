"""Check the exported pipeline and create a local table for human error analysis."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

from clean import lines, SPLITS, fingerprint
from backend import topics


def cell(text):
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text


def verify(out):
    clean = out / "clean"
    audit = json.loads((clean / "audit.json").read_text())
    metrics = json.loads((out / "metrics.json").read_text())
    seen, ids, docs = set(), set(), set()
    for split in SPLITS:
        rows = list(lines(clean / f"{split}.jsonl"))
        current = {r["document"] for r in rows if r["task"] == "privacy"}
        assert not (docs & current)
        docs.update(current)
        for row in rows:
            key = fingerprint(row["text"])
            assert key and key not in seen and row["id"] not in ids
            seen.add(key)
            ids.add(row["id"])
            assert row["split"] == split
            if row["task"] == "privacy":
                assert all(row["votes"][lab] >= 2 for lab in row["labels"])
    assert len(ids) == audit["kept"]
    for r in lines(clean / "exclusions.jsonl"):
        assert r["id"] not in ids
        ids.add(r["id"])
    assert len(ids) == audit["input"]
    file = out / "topics.json.gz"
    assert sha256(file.read_bytes()).hexdigest() == metrics["sha256"]
    export = []
    counts = Counter()
    with patch.object(topics, "PATH", file):
        topics.load_model.cache_clear()
        model, vocab = topics.load_model()
        for r, p in zip(rows, lines(out / "test_predictions.jsonl"), strict=True):
            assert r["id"] == p["id"] and r["labels"] == p["actual"]
            x = topics.features(r["text"], vocab, model["idf"])
            route, cid, _, hints, aligned = topics.predict(x, model)
            assert (route, cid, hints, aligned) == (p["route"], p["cluster"], p["hints"], p["aligned"])
            assert set(aligned) <= set(hints) <= set(metrics["enabled"])
            actual = set(r["labels"]) & set(topics.CUES)
            missing, extra = actual - set(hints), set(hints) - actual
            counts.update(tp=len(actual & set(hints)), fp=len(extra), fn=len(missing))
            state = "both" if missing and extra else "missed" if missing else "extra" if extra else (
                "matched" if actual else "no target")
            export.append([state, r["task"], r["id"], cell(r["text"]), " | ".join(r["labels"]),
                           " | ".join(hints), " | ".join(sorted(missing)), " | ".join(sorted(extra)),
                           route, cid, " | ".join(aligned)])
        topics.load_model.cache_clear()
    assert all(metrics["hints"]["micro"][k] == v for k, v in counts.items())
    assert len(export) == metrics["test_rows"]
    with (out / "review_test.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["comparison", "source_task", "id", "clean_text", "source_labels", "suggested_labels",
                    "missed_labels", "extra_labels", "predicted_task", "cluster", "cluster_aligned"])
        w.writerows(sorted(export, key=lambda row: (row[0] in ("no target", "matched"), row[0], row[2])))
    print(f"Verified {len(ids)} source IDs, {len(seen)} distinct passages, {len(docs)} privacy documents.")
    print("Test topics", dict(counts), "passage comparison", dict(Counter(r[0] for r in export)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    verify(parser.parse_args().out)
