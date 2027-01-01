"""Deterministic checks with mocked Ollama. The live comparison is in ml/."""
import contextlib
from copy import deepcopy
import io
import json
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

with contextlib.redirect_stdout(io.StringIO()):
    from backend import main
from backend import verification as verify


def item(score=10, quote="We sell your personal data to brokers."):
    return {"category": "sale", "quote": quote, "action": "Check this.",
            "score": score, "severity": "Critical" if score == 10 else "Unknown",
            "vector": "original", "metrics": {"I": {"points": 4}}}


def response(value, reason="stop"):
    return SimpleNamespace(done_reason=reason, message=SimpleNamespace(content=json.dumps(value)),
                           done=True, eval_count=10, eval_duration=0, total_duration=0)


def finding(category, quote):
    return dict(category=category, quote=quote, explanation="Test interpretation.",
                **{key: {"points": None, "evidence": ""} for key in ("I","E","UC","R")})


class VerificationTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"POLICY_LENS_PH": "guide", "POLICY_LENS_ML": "0"})
        env.start()
        self.addCleanup(env.stop)

    def test_no_eligible_items_no_secondary_call(self):
        with patch.object(verify.reviewer, "chat") as mock:
            for items in ([], [item(6), item(0)]):
                out, meta = verify.cross_check(items, "section", "local")
                self.assertEqual(meta["status"], "skipped")
                self.assertEqual(out, items)
            mock.assert_not_called()

    def test_one_bounded_call_no_scores_or_model_explanations_sent(self):
        items = [item(6), item(None), item(7), item(4, "We share your data unless you object.")]
        before = deepcopy(items)
        decisions = {"q1": "supported", "q2": "denied", "q3": "unclear"}
        with patch.object(verify.reviewer, "chat", return_value=response(decisions)) as mock:
            out, meta = verify.cross_check(items, "Test section", "local")
        self.assertEqual(meta["requested"], 3)
        self.assertEqual(meta["status"], "complete")
        self.assertEqual(mock.call_count, 1)
        sent = json.loads(mock.call_args.kwargs["messages"][1]["content"])
        self.assertEqual(sent["section"], "Test section")
        self.assertEqual(set(sent["candidates"]), set(decisions))
        for value in sent["candidates"].values():
            self.assertEqual(set(value), {"category", "quote"})
        self.assertEqual(items, before)
        self.assertNotIn("verification", out[0])
        self.assertIsNone(out[1]["score"])
        for index, trigger in [(1, "unscored"), (2, "high"), (3, "qualified")]:
            self.assertEqual(out[index]["verification"]["trigger"], trigger)
            self.assertEqual(out[index]["verification"]["initial_score"], before[index]["score"])
            self.assertEqual(out[index]["metrics"], before[index]["metrics"])
            self.assertEqual(out[index]["vector"], before[index]["vector"])
            self.assertIsNone(out[index]["score"])

    def test_failure_does_not_replace_a_verified_score_or_log_input(self):
        for fault in (TimeoutError("private text"), response({}), response({"q0": "supported"}, "length"),
                      response({"q0": "supported", "score": 0}), response({"q0": "illegal"}),
                      response({"q0": ["supported"]}), response({"wrong": "supported"})):
            with self.subTest(fault=type(fault).__name__):
                with patch.object(verify.reviewer, "chat", side_effect=[fault]), \
                     self.assertLogs("uvicorn.error", level="WARNING") as log:
                    out, meta = verify.cross_check([item()], "private text", "local")
                self.assertNotIn("private text", str(log.output))
                self.assertEqual(meta["status"], "unavailable")
                self.assertEqual(out[0]["verification"]["decision"], "unavailable")
                self.assertEqual(out[0]["score"], 10)

    def test_only_verified_finding_passes_to_second_reader(self):
        raw = ("We sell every user's precise GPS history to advertisers each week. "
               "Users cannot opt out. Once sold, copies cannot be retrieved or erased.")
        quote = raw.split(". ")[0] + "."
        event = response({"findings": [finding("sale", quote), finding("sale", "Invented phrase outside policy.")]})
        for decision in ("supported", "wrong_topic", "denied", "unclear"):
            with self.subTest(decision=decision), \
                    patch.object(main.ai, "chat", return_value=[event]) as first, \
                    patch.object(verify.reviewer, "chat", return_value=response({"q0": decision})) as second:
                result = main.run_model(raw, "dual")
                self.assertEqual(first.call_args.kwargs["model"], main.MODELS["fast"])
                self.assertEqual(second.call_args.kwargs["model"], main.MODELS["deep"])
                self.assertEqual(result["discarded"], 1)
                self.assertEqual(result["verification"]["requested"], 1)
                self.assertEqual(len(result["findings"]), 1)
                f = result["findings"][0]
                self.assertEqual(f["verification"]["initial_score"], 10)
                self.assertEqual(f["quote"], quote)
                self.assertEqual(f["score"], 10 if decision == "supported" else None)
                self.assertEqual("ph_reference" in f, decision == "supported")

    def test_promises_without_exceptions_excluded_before_review(self):
        phrases = ["You can cancel at any time.", "We do not sell your location history or disclose it to advertisers."]
        event = response({"findings": [finding("termination", phrases[0]), finding("deletion", phrases[1])]})
        with patch.object(main.ai, "chat", return_value=[event]), patch.object(verify.reviewer, "chat") as check:
            result = main.run_model(" ".join(phrases), "dual")
        self.assertEqual(result["denials_removed"], 2)
        self.assertFalse(result["findings"])
        check.assert_not_called()

    def test_conflicting_statements_survive_even_if_models_agree(self):
        denied = "We never sell your precise GPS history."
        offered = "We sell your precise GPS history to advertisers every week."
        follow = " Users cannot opt out. Copies cannot be recalled."
        raw = denied + " " + offered + follow
        event = response({"findings": [finding("sale", offered)]})
        with patch.object(main.ai, "chat", return_value=[event]), \
                patch.object(verify.reviewer, "chat", return_value=response({"q0":"supported"})):
            for mode in ("fast", "dual"):
                result = main.run_model(raw, mode)
                f, = result["findings"]
                self.assertEqual(f["conflicting_quote"], denied)
                self.assertIsNone(f["score"])
                self.assertNotIn("ph_reference", f)
                if mode == "dual":
                    self.assertEqual(f["verification"]["decision"], "unclear")
                    self.assertEqual(f["verification"]["model_decision"], "supported")
            for different in ("We never sell your email address.",
                              "We never sell your precise GPS history except to advertisers."):
                other = main.run_model(different + " " + offered + follow, "fast")["findings"][0]
                self.assertNotIn("conflicting_quote", other)
                self.assertEqual(other["score"], 10)

    def test_conditional_denial_needs_a_reader(self):
        for conjunction in ("except", "unless", "but", "only if", "subject to"):
            text = f"We do not sell data {conjunction} we have your permission."
            with patch.object(verify.reviewer, "chat", return_value=response({"q0":"denied"})):
                out, _ = verify.cross_check([item(8, text)], text, "local")
            self.assertEqual(out[0]["verification"]["decision"], "unclear")
            self.assertEqual(out[0]["verification"]["model_decision"], "denied")
            self.assertTrue(out[0]["verification"]["qualification"])
            self.assertIsNone(out[0]["score"])

    def test_local_reviewer_device_choice(self):
        for device in ("cpu", "auto"):
            with patch.dict(os.environ, {"POLICY_LENS_REVIEWER": device}), \
                    patch.object(verify.reviewer, "chat", return_value=response({"q0":"supported"})) as check:
                verify.cross_check([item()], "text", "local")
                options = check.call_args.kwargs["options"]
                self.assertEqual(options.get("num_gpu"), 0 if device == "cpu" else None)

    def test_modes_and_startup_fallback(self):
        for available, expected in [(["fast","deep"], "dual"), (["fast"], "fast"), (["deep"], "deep")]:
            models = [SimpleNamespace(model=main.MODELS[m]) for m in available]
            with patch.object(main.ai, "list", return_value=SimpleNamespace(models=models)), \
                    patch.object(main.ai, "generate") as warm:
                ready = main.run_model(None, "dual", True)
                self.assertEqual(ready["mode"], expected)
                self.assertEqual(ready["fallback"], expected != "dual")
                self.assertEqual(warm.call_count, 1)
                self.assertEqual(warm.call_args.kwargs["model"], main.MODELS[available[0]])
        text = "We sell your personal information to advertisers."
        event = response({"findings": [finding("sale", text)]})
        with patch.object(main.ai, "chat", return_value=[event]), patch.object(verify.reviewer, "chat") as check:
            for mode in ("fast", "deep"):
                self.assertIsNone(main.run_model(text, mode)["verification"])
            check.assert_not_called()


if __name__ == "__main__":
    unittest.main()
