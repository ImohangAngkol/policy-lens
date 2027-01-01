"""Replay every test passage through the installed path with cached MiniLM values."""
import argparse
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
from unittest.mock import patch

import numpy as np

from clean import lines
from encode import identity
from backend import topics

POLICIES = {"auto":"Balanced", "selective":"Selective", "classic":"Original"}


def evaluate(clean, out):
    info = json.loads((out/"metrics.json").read_text(encoding="utf-8"))
    test = clean/"test.jsonl"
    assert sha256(test.read_bytes()).hexdigest() == info["inputs"]["test"]
    assert sha256(topics.PATH.read_bytes()).hexdigest() == info["base_sha256"]
    code = identity(test, info["digest"])
    dense = np.load(out/f"test-{code}.npy", allow_pickle=False)
    weights = out/"topics-v2.json.gz"
    assert sha256(weights.read_bytes()).hexdigest() == info["weights_sha256"]
    with (out/"predictions.csv").open(encoding="utf-8-sig") as f:
        predicted = list(csv.DictReader(f))
    old_path = clean.parent/"test_predictions.jsonl"
    previous = {r["id"]:r["hints"] for r in lines(old_path)}
    cases = []
    reverse = {v:k for k,v in topics.CUES.items()}
    assert len(reverse) == len(topics.CUES)
    with patch.object(topics, "UPGRADE", weights), patch.dict(os.environ, {"POLICY_LENS_ML":"1", "POLICY_LENS_TOPICS":"auto"}):
        topics.load_upgrade.cache_clear()
        for row, vec, report in zip(lines(test), dense, predicted, strict=True):
            assert row["id"] == report["id"]
            expected = set(row["labels"]) & set(topics.CUES)
            def gold(kind):
                return set(filter(None, report[kind].split(" | ")))
            assert gold("classic") == set(previous[row["id"]])
            outputs = {}
            with patch.object(topics, "local_vector", lambda text, expected:vec.tolist()):
                for policy in POLICIES:
                    guidance = topics.guidance(row["text"], policy)
                    assert guidance["enabled"] and not guidance["fallback"]
                    labels = {reverse[cue] for cue in guidance["topics"]}
                    assert len(labels) <= 2 and set(guidance["aligned"]) <= set(guidance["topics"])
                    outputs[policy] = labels
            assert outputs["auto"] == gold(info["default"])
            assert outputs["classic"] == gold("classic")
            assert outputs["selective"] == gold("classic") & gold("hybrid")
            cases.append((row, expected, outputs))
    topics.load_upgrade.cache_clear()
    records = []
    for policy, title in POLICIES.items():
        tp = fp = fn = count = 0
        for row, target, outputs in cases:
            chosen = outputs[policy]
            tp += len(chosen & target)
            fp += len(chosen - target)
            fn += len(target - chosen)
            count += int(bool(chosen))
        summary = dict(mode=title, tp=tp, fp=fp, fn=fn, hinted=count, precision=tp/max(1,tp+fp),
                       recall=tp/max(1,tp+fn), f1=2*tp/max(1,2*tp+fp+fn))
        print(summary)
        records.append(summary)
    with (out/"popup_modes.csv").open("w", encoding="utf-8-sig",newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(records[0]))
        w.writeheader()
        w.writerows(records)
    with (out/"review_changes.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w=csv.writer(f)
        w.writerow(["id","text","targets","original","balanced","selective","added_correct","added_extra","lost_correct"])
        for r, target, modes in cases:
            old, new = modes["classic"], modes["auto"]
            if old == new:
                continue
            passage = r["text"]
            if passage.lstrip().startswith(("=","+","-","@")):
                passage = "'" + passage
            w.writerow([r["id"],passage]+[" | ".join(sorted(labels)) for labels in
                                         (target,old,new,modes["selective"],(new-old)&target,
                                          (new-old)-target,(old-new)&target)])


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--clean",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    evaluate(args.clean,args.out)
