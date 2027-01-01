"""Counterfactual checks for PLSS source rules. No model or Internet required."""
import unittest

from backend.evidence import MONEY, supported_findings, trial_without_charge
from backend.scoring import Finding, grade


def scored(source, category, quote=None, **kwargs):
    quote = quote or source
    # Even a confident model must supply appropriate evidence.
    item = Finding.model_validate(dict(
        category=category, quote=quote, explanation="Fictional model response.",
        **{key:dict(points=2, evidence=quote[:50]) for key in ("I", "E", "UC", "R")}))
    result = grade(item, source, **kwargs)
    if result:
        assert result["quote"] == source[result["quote_start"]:result["quote_end"]]
        for key, metric in result["metrics"].items():
            if metric["points"] is not None:
                proof = metric["evidence"]
                assert proof in source
                assert len(proof) >= 5 or (key == "I" and category == "renewal" and MONEY.fullmatch(proof))
    return result


class ScoreTests(unittest.TestCase):
    contract = "The subscription renews monthly for PHP 350. Cancel 3 days before billing."
    sensitive = "We share precise location history with brokers every week. Members cannot opt out."

    def test_same_source_different_recovery(self):
        for ending, target in [("Payments are fully refundable.", 5),
                               ("Payments are partially refundable.", 6),
                               ("Payments are non-refundable.", 7), ("", None)]:
            with self.subTest(ending=ending):
                self.assertEqual(scored(self.contract + " " + ending, "renewal", self.contract)["score"], target)

    def test_no_reversal_from_mandatory_participation(self):
        output = scored(self.sensitive, "sharing")
        self.assertEqual(output["vector"], "PLSS:1.0/I:4/E:2/UC:2/R:X")
        self.assertEqual(output["severity"], "Unknown")
        self.assertIsNone(output["score"])
        output = scored(self.sensitive + " Copies cannot be recalled.", "sharing", self.sensitive)
        self.assertEqual(output["score"], 10)

    def test_dissent_silence_and_mixed_fees(self):
        for ending in ["All payments are refundable except for renewals.",
                       "All payments are fully refundable but no refunds apply to this plan.",
                       "All payments are not fully refundable.",
                       "All payments are fully refundable. Payments are non-refundable.",
                       "All shipping fees are fully refundable.",
                       "Payments for a separate course are fully refundable.",
                       "We provide a different service. Payments are fully refundable.",
                       "All payments are fully refundable if approved."]:
            with self.subTest(ending=ending):
                result = scored(self.contract + " " + ending, "renewal", self.contract)
                self.assertIsNone(result["score"])
                self.assertIsNone(result["metrics"]["R"]["points"])

    def test_paragraph_and_distance(self):
        for gap in ["\n\n", "\r\n \r\n", " " * 165]:
            text = self.sensitive + gap + "Copies cannot be erased."
            self.assertIsNone(scored(text, "sharing", self.sensitive)["score"])
        self.assertIsNone(scored(self.sensitive + "\n\nCopies cannot be erased.", "sharing")["score"])

    def test_controls_cannot_substitute_for_appeal(self):
        t = "All subscribers must resolve claims by binding arbitration. There is no opt-out."
        self.assertEqual(scored(t, "arbitration")["vector"], "PLSS:1.0/I:3/E:2/UC:2/R:X")
        self.assertEqual(scored(t+" The award cannot be appealed.", "arbitration")["score"], 9)

    def test_mixed_denial_and_duplicate_quotes(self):
        denial = "We do not share precise location data with everyone every month. Users cannot opt out. Copies cannot be recalled."
        self.assertIsNone(scored(denial, "sharing")["score"])
        same = self.contract + "\n\n" + self.contract + " Fees are non-refundable."
        r = scored(same, "renewal", self.contract)
        self.assertEqual(r["quote_start"], same.rindex(self.contract))
        self.assertEqual(r["score"], 7)

    def test_invented_quote_and_partial_phrase(self):
        self.assertIsNone(scored("We do not sell personal data.", "sale", "We sell personal data."))
        self.assertIsNone(scored(self.sensitive, "sharing", "Members cannot opt out.")["score"])
        self.assertTrue(trial_without_charge("Your free trial expires in 7 days. We won't charge you."))
        self.assertFalse(trial_without_charge("You will not be charged today. Your plan renews automatically."))
        self.assertFalse(trial_without_charge("We will not charge you unless you cancel."))

    def test_control_word_alone_never_means_reversal(self):
        r = scored("Everyone must provide an address and cannot opt out.", "sensitive")
        self.assertIsNone(r["metrics"]["R"]["points"])

    def test_qualifications_and_duplicate_spans(self):
        good = "The plan renews monthly. Payments are fully refundable."
        promise = scored(good, "refund", "Payments are fully refundable.")
        risk = scored(good, "renewal", "The plan renews monthly.")
        self.assertEqual(supported_findings([promise, risk, risk], good), [risk])
        conditional = "Payments are fully refundable only for 48 hours."
        limited = scored(conditional, "refund", "Payments are fully refundable")
        self.assertEqual(supported_findings([limited], conditional), [limited])

    def test_price_spelling_does_not_change_rating(self):
        for amount in ["₱9", "₱99", "₱250", "PHP 250", "PHP250", "₱250.00", "₱1,250.50", "€3", "£25", "$250", "USD 50"]:
            with self.subTest(amount=amount):
                clause = f"All paid memberships renew monthly at {amount}."
                source = clause + " Cancel at least 48 hours before renewal. Payments are fully refundable on request."
                result = scored(source, "renewal", clause)
                self.assertEqual(result["score"], 5)
                self.assertEqual(result["metrics"]["I"]["evidence"], amount)
                self.assertEqual(result["metrics"]["I"]["status"], "in_quote")

    def test_prices_must_be_clear_and_grounded(self):
        for price in ["250", "₱0.00", "₱0", "PHP", "₱1,25", "₱12.999", "₱-20", "-$10",
                      "₱20–50", "up to ₱900", "USD 20 or PHP 900", "₱50 off", "₱250/month, subject to approval",
                      "₱250 for setup", "₱100 or 200", "₱10.00%", "₱1x", "₱49.9.5", "₱250 except on weekends"]:
            with self.subTest(price=price):
                item = scored(f"Your plan renews monthly at {price}.", "renewal")
                self.assertIsNone(item["metrics"]["I"]["points"])
        for negation in ("doesn't", "won’t", "no longer"):
            item = scored(f"Your subscription {negation} renew monthly for ₱250.", "renewal")
            self.assertIsNone(item["metrics"]["I"]["points"])

    def test_renewal_price_cannot_duplicate_a_data_sale(self):
        price = "All paid memberships renew monthly at ₱250."
        full = price + " Cancel at least 48 hours before renewal to prevent a charge."
        wrong = scored(full, "sale", price)
        renewal = scored(full, "renewal")
        self.assertEqual(supported_findings([wrong, renewal], full), [renewal])
        self.assertEqual(supported_findings([renewal, wrong], full), [renewal])
        mixed = "We sell location data when your subscription renews."
        both = [scored(mixed, cat) for cat in ("sale", "renewal")]
        self.assertEqual(supported_findings(both, mixed), both)

    def test_trial_that_converts_still_goes_to_review(self):
        ends = "There is no payment when your trial ends."
        converts = ends + " The paid subscription renews weekly."
        item = scored(ends, "renewal")
        self.assertEqual(supported_findings([item], ends), [])
        self.assertEqual(supported_findings([item], converts), [item])

    def test_reference_and_live_rules_are_separate(self):
        r = scored(self.sensitive, "sharing", reference=True)
        self.assertEqual(r["score"], 8)
        self.assertEqual(r["assessment"], "reference")
        self.assertEqual(scored(self.sensitive, "sharing")["assessment"], "source_rules")


if __name__ == "__main__":
    unittest.main()
