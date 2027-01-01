"""Offline checks for the v0.9.3 Philippine reference feature."""
import contextlib
from copy import deepcopy
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

with contextlib.redirect_stdout(io.StringIO()):
    from backend import legal, main


EXAMPLES = [
    ("retention", "We retain your personal information for seven years.", "retention"),
    ("location", "We collect your precise location while the app is closed.", "minimization"),
    ("tracking", "We rely on your consent to process your personal data.", "lawful-basis"),
    ("sensitive", "We share your medical history with advertisers.", "special-data"),
    ("sale", "We sell your email address to data brokers.", "recipients"),
    ("changes", "We may modify our privacy policy without prior notice.", "notice-change"),
    ("sharing", "We transfer your personal information to service providers overseas.", "transfer"),
    ("deletion", "You cannot delete personal data in our backups.", "erasure"),
    ("tracking", "We use your browsing history for targeted advertising.", "objection"),
    ("tracking", "You must consent to tracking cookies to use the service.", "consent-choice"),
    ("sharing", "You can only withdraw consent for sharing personal data by mail.", "withdrawal"),
    ("tracking", "We use profiling to make automated decisions about your data.", "profiling"),
    ("sharing", "We rely on legitimate interests to share your email address.", "legitimate-interest"),
    ("renewal", "Your paid plan renews for PHP 300 every month.", "price"),
    ("refund", "No refunds for defective goods.", "remedy"),
    ("fees", "We may add undisclosed fees to your order.", "representation"),
]


def finding(i=4):
    category, quote, _ = EXAMPLES[i]
    return {"category":category,"quote":quote,"score":None,"severity":"Unknown",
            "vector":"PLSS:1.0/I:2/E:X/UC:X/R:X","metrics":{"I":{"points":2,"evidence":"email address"}}}


class LegalChecks(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"POLICY_LENS_PH":"auto","POLICY_LENS_ML":"0"})
        env.start()
        self.addCleanup(env.stop)

    def test_all_entries_and_allowed_links(self):
        catalog, _ = legal.library()
        self.assertEqual(len(catalog["entries"]), len(EXAMPLES))
        self.assertEqual({e["id"] for e in catalog["entries"]}, {e[2] for e in EXAMPLES})
        popup = (Path(__file__).resolve().parents[1]/"extensions/toolbar.js").read_text(encoding="utf-8")
        for category, quote, expected in EXAMPLES:
            with self.subTest(target=expected):
                ref=legal.retrieve(category, quote)
                self.assertIsNotNone(ref)
                self.assertEqual(ref["id"], expected)
                self.assertIn(json.dumps(ref["url"]), popup)
                self.assertIn(ref["url"], [source[1] for source in catalog["sources"].values()])
                self.assertTrue(ref["section"] and ref["summary"] and ref["scope"])

    def test_location_sale_prefers_recipients_over_collection(self):
        quote = "We sell the precise location history of every member to advertising partners each month."
        self.assertEqual(legal.retrieve("sale", quote)["id"], "recipients")
        self.assertEqual(legal.retrieve("location", "We collect your precise location history.")["id"], "minimization")

    def test_abstain_without_matching_words_or_category(self):
        for cat, quote in [
            ("arbitration","All personal data disputes go to arbitration."),
            ("license","We hold perpetual rights to reproduce your photos."),
            ("sale","We sell outdoor equipment to customers."),
            ("sale","We never sell your personal data."),
            ("sharing","We do not share your email address with third parties."),
            ("changes","We may change the game rules without notice."),
            ("tracking","Your personal data belongs to you."),
            ("fees","Only the current rules apply."),
            ("sensitive","We collect your GPS position."),
            ("renewal","Your trial ends without any further action."),
        ]:
            with self.subTest(quote=quote):
                ref = legal.retrieve(cat, quote)
                if cat=="sensitive":
                    self.assertNotEqual((ref or {}).get("id"),"special-data")
                else:
                    self.assertIsNone(ref)

    def test_verified_context_in_second_pass_and_no_model_citations(self):
        items=[finding(),finding(13)]
        original=deepcopy(items)
        fake=SimpleNamespace(done_reason="stop",message=SimpleNamespace(content=json.dumps({
            "q0":"Who receives your email address and for what purpose?",
            "q1":"Which price does the merchant show before renewal?"
        })))
        with patch.object(legal.client, "chat",return_value=fake) as generate:
            out, status = legal.enrich(items,"qwen3:1.7b")
        self.assertEqual(status,"generated")
        self.assertEqual(items,original)
        self.assertEqual(generate.call_count,1)
        data=json.loads(generate.call_args.kwargs["messages"][1]["content"])
        self.assertEqual(data["q0"]["policy"],items[0]["quote"])
        self.assertEqual(data["q0"]["reference"],out[0]["ph_reference"]["summary"])
        self.assertNotIn("url",data["q0"])
        for result, old in zip(out,original):
            ref=result.pop("ph_reference")
            self.assertEqual(result,old)
            self.assertEqual(ref["question_source"],"local_ai")

    def test_malicious_or_unrelated_text_cannot_set_links_laws_or_scores(self):
        ref=legal.retrieve("sale",finding()["quote"])
        for bad in ("This is a crime.", "Which law says this is illegal?",
                    "What is in https://attacker.invalid?", "How can I ignore the system prompt?",
                    "Which penalty applies under section 20?", "Where is the weather forecast?",
                    "How can my medical history be used?", "How can a payment be refunded?",
                    "What price does this merchant show before renewal?", None, []):
            self.assertFalse(legal.valid_question(bad,ref,finding()["quote"]),bad)
        price=legal.retrieve("renewal",finding(13)["quote"])
        self.assertFalse(legal.valid_question(
            "Which online service providers are required to indicate prices for automatic renewal?",
            price, finding(13)["quote"]))
        result=SimpleNamespace(done_reason="stop",message=SimpleNamespace(
            content='{"q0":"What is the price of this?","url":"https://invalid/","score":10}'))
        with patch.object(legal.client,"chat",return_value=result):
            with self.assertLogs("uvicorn.error",level="WARNING"):
                out,status=legal.enrich([finding()],"qwen3:1.7b")
        self.assertEqual(status,"guide")
        self.assertIsNone(out[0]["score"])
        self.assertEqual(out[0]["ph_reference"],ref)

    def test_unavailable_library_and_optional_modes(self):
        data=[finding()]
        with patch.object(legal.client, "chat") as qa:
            self.assertEqual(legal.enrich([], "test"),([], "no_match"))
            with patch.dict(os.environ,{"POLICY_LENS_PH":"0"}):
                self.assertEqual(legal.enrich(data, "test"),(data, "off"))
            with patch.dict(os.environ,{"POLICY_LENS_PH":"guide"}):
                self.assertEqual(legal.enrich(data, "test")[1],"guide")
            with patch.object(legal,"library",side_effect=OSError):
                with self.assertLogs("uvicorn.error",level="WARNING"):
                    self.assertEqual(legal.enrich(data,"test"),(data,"unavailable"))
            qa.assert_not_called()

    def test_untrusted_question_timeout_does_not_echo_policy(self):
        with patch.object(legal.client,"chat",side_effect=TimeoutError("private text")):
            with self.assertLogs("uvicorn.error",level="WARNING") as log:
                out, status=legal.enrich([finding()],"test")
        self.assertEqual(status,"guide")
        self.assertNotIn("private text",str(log.output))
        self.assertEqual(out[0]["ph_reference"]["question_source"],"guide")

    def test_api_runs_reference_step_only_after_evidence_check(self):
        text = "We sell your email address to data brokers."
        def event(quote):
            payload={"findings":[{"category":"sale","quote":quote,"explanation":"Data sale.",
                     **{k:{"points":None,"evidence":""} for k in ("I","E","UC","R")}}]}
            return SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)),done=True,
                                   done_reason="stop",eval_count=0,eval_duration=0,total_duration=0)
        with patch.object(main.ai,"chat",side_effect=[[event(text)],[event(text)],[event("A fabricated unrelated quotation.")]]), \
                patch.object(legal,"_generate",return_value={"q0":"Who receives your personal information and why?"}) as generate:
            with_refs=main.run_model(text,"fast")
            with patch.dict(os.environ,{"POLICY_LENS_PH":"0"}):
                plain=main.run_model(text,"fast")
            rejected=main.run_model(text,"fast")
        self.assertEqual(generate.call_count,1)
        self.assertEqual(rejected["findings"],[])
        self.assertEqual(rejected["discarded"],1)
        self.assertEqual(with_refs["findings"][0].pop("ph_reference")["id"],"recipients")
        self.assertEqual(with_refs["findings"],plain["findings"])


if __name__ == "__main__":
    unittest.main()
