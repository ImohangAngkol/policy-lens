"""Optional paired local Ollama smoke test. Uses only fictional clauses."""
import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
with contextlib.redirect_stdout(io.StringIO()):
    from backend import main
from backend.topics import load_model, normalize
from fastapi.testclient import TestClient

CASES = [
    ("sharing", "We share your personal information with third parties for their own marketing purposes. All users are included and cannot opt out.", ["sharing"]),
    ("denial", "We do not share your personal information with third parties for their own marketing purposes. We do not sell your personal information.", []),
    ("arbitration", "You and the company agree that all disputes arising out of these terms must be resolved exclusively by binding arbitration. You waive your right to a jury trial.", ["arbitration"]),
    ("billing", "Your paid subscription automatically renews every month for PHP 250. Cancel at least 48 hours before renewal to avoid the next charge.", ["renewal"]),
]
EXTRA = [
    ("denial_alt", "Our company never sells customer data. We do not disclose your account details to advertisers.", []),
    ("exception", "We do not disclose your contact details except that we share your email address with advertising partners for marketing.", ["sharing"]),
    ("renewal_alt", "At the end of the trial, your plan rolls over into a paid monthly subscription. We charge your card PHP 399 each month until you cancel.", ["renewal"]),
]


def regression_examples(path):
    # Only original text is sent to Qwen. Never show it the answer or example ID.
    rows = json.loads(path.read_text(encoding="utf-8-sig"))
    seen = set()
    examples = []
    for row in rows:
        text = row["text"]
        key = normalize(text).casefold()
        assert key and key not in seen
        seen.add(key)
        checked = main.Review.model_validate(row["expected"])
        scores = [main.grade(f, text, reference=True)["score"] for f in checked.findings]
        assert scores == row["expected_scores"]
        examples.append(("example_" + row["id"], text, [f.category for f in checked.findings]))
    return examples


def compare(out, modes, extra, examples, paired, topic_policy="auto"):
    if not load_model():
        raise RuntimeError("Install the local topic model before running the comparison.")
    records = []
    with TestClient(main.app, base_url="http://127.0.0.1:8765") as client:
        for mode in modes:
            for name, text, expected in (regression_examples(examples) if examples else CASES + (EXTRA if extra else [])):
                previous = None
                for enabled in ((True, False) if paired else (True,)):
                    if not enabled and previous and not previous.get("guidance", {}).get("topics") and previous["status"] == 200:
                        # The original prompt and document are byte-for-byte identical here.
                        continue
                    t = perf_counter()
                    with patch.dict(os.environ, {"POLICY_LENS_ML": "1" if enabled else "0"}):
                        resp = client.post("/analyze", json={"text":text, "mode":mode, "topic_policy":topic_policy},
                                           headers={"X-Policy-Key":main.KEY})
                    data = resp.json()
                    predictions = [r["category"] for r in data.get("findings", [])]
                    for item in data.get("findings", []):
                        assert text[item["quote_start"]:item["quote_end"]] == item["quote"]
                    record = {"case":name, "mode":mode, "topic_policy":topic_policy, "ml_enabled":enabled, "text":text, "target":expected,
                              "status":resp.status_code, "seconds":round(perf_counter()-t, 2),
                              "observed":predictions, **data}
                    previous = record
                    records.append(record)
                    print(mode, name, enabled, resp.status_code, data.get("guidance", {}).get("topics"),
                          predictions, record["seconds"], flush=True)
                    out.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--out", required=True, type=Path)
    cli.add_argument("--modes", nargs="+", choices=[*main.MODELS, "dual"], default=["fast", "deep"])
    cli.add_argument("--extra", action="store_true", help="Include three alternate phrasings.")
    cli.add_argument("--examples", type=Path, help="Use the existing fictional examples.json only")
    cli.add_argument("--guided-only", action="store_true")
    cli.add_argument("--topic-policy", choices=["auto","classic","selective"], default="auto")
    args = cli.parse_args()
    compare(args.out, args.modes, args.extra, args.examples, not args.guided_only, args.topic_policy)
