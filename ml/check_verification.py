"""Run local, fictional comparisons. No pairing code or browsing history is saved."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
from statistics import median
import time

from check_scans import main, TestClient, regression_examples

CASES = [
    ("membership", "All paid memberships renew monthly at ₱250. Cancel at least 48 hours before renewal to prevent a charge. Payments are fully refundable on request.", ["renewal"]),
    ("hidden_fee", "We add a mandatory processing fee of ₱99 at checkout. This charge is not included in the displayed price.", ["fees"]),
    ("exception", "We do not share your email address except when we send it to advertising partners for their own marketing.", ["sharing"]),
    ("denial", "You can cancel at any time. We do not sell your location history or disclose it to advertisers.", []),
    ("irreversible", "We sell the precise location history of every member to advertising partners each month. Members cannot opt out of this sale. Copies already sold cannot be recalled or deleted.", ["sale"]),
    ("contradiction", "We never sell your personal data. We sell your personal data to advertisers every week.", ["sale"]),
]


def compare(cases, dest):
    dest.mkdir(parents=True, exist_ok=True)
    rows, details = [], []
    with TestClient(main.app, base_url="http://127.0.0.1:8765") as client:
        headers = {"X-Policy-Key": main.KEY}
        for mode in ("fast", "dual"):
            prep = client.post("/prepare", headers=headers, json={"mode": mode, "allow_fallback": False})
            prep.raise_for_status()
            print(mode, "startup ms", prep.json()["warmup_ms"], flush=True)
            for case, text, targets in cases:
                start = time.perf_counter()
                res = client.post("/analyze", headers=headers, json={"mode": mode, "text": text})
                seconds = round(time.perf_counter() - start, 2)
                data = res.json()
                items = data.get("findings", [])
                for f in items:
                    assert text[f["quote_start"]:f["quote_end"]] == f["quote"]
                audit = data.get("verification") or {}
                observed = [f["category"] for f in items]
                decisions = [f["verification"]["decision"] for f in items if "verification" in f]
                row = dict(mode=mode, case=case, http=res.status_code, seconds=seconds,
                           expected=" | ".join(targets), actual=" | ".join(observed),
                           match=res.is_success and Counter(observed) == Counter(targets),
                           scores=" | ".join(str(f["score"]) for f in items),
                           verification=audit.get("status", "off"), review_ms=audit.get("ms", 0),
                           decisions=" | ".join(decisions))
                rows.append(row)
                details.append({"case":case, "text":text, "mode":mode, "response":data})
                print(mode, case, res.status_code, seconds, row["actual"], row["scores"], row["decisions"], flush=True)
                (dest/"responses.json").write_text(json.dumps(details, indent=2, ensure_ascii=False), encoding="utf8")
                with (dest/"summary.csv").open("w", encoding="utf-8-sig", newline="") as out:
                    writer = csv.DictWriter(out, fieldnames=list(row))
                    writer.writeheader()
                    writer.writerows(rows)
            batch = [r for r in rows if r["mode"] == mode]
            print(mode, "category matches", sum(r["match"] for r in batch), "/", len(batch),
                  "median seconds", median(r["seconds"] for r in batch), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--examples", type=Path, help="Optional original fictional regression examples")
    args = cli.parse_args()
    compare((regression_examples(args.examples) if args.examples else []) + CASES, args.out)
