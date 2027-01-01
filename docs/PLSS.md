# Policy Lens Severity Score · draft 1.0

PLSS ranks an individual agreement clause for human review. PLSS is a student proposal inspired by FIRST's CVSS severity bands. It does not measure software exploitability, the likelihood that a company exercises a right, legal compliance or overall site safety.

Use only integers and a contiguous supporting excerpt for each assessment. The quote must match a contiguous passage in the submitted section. Whitespace differences are allowed. The report uses the original wording. Evidence must be inside the quote or within 160 characters on either side without crossing a blank paragraph. Model excerpts and reference annotations require at least five characters. The live renewal rule can use a shorter price only after matching a complete, positive currency amount in the source. It rejects ambiguous prices including recognized ranges and competing amounts. If a passage repeats in one section, choose the occurrence with the most supported metrics. An absent, distant or unmatched metric stays unknown. Exported quote_start and quote_end are zero-based Unicode character offsets in the trimmed submitted text, with the end excluded. X means ambiguous, absent or unmatched. Never convert silence to zero.

|Metric|0|1|2|3|4|
|---|---|---|---|---|---|
|I · consequence|Explicitly no harm|Nuisance|Ordinary charge or limited disclosure|Substantial loss or surrender of rights|Sensitive data exposure or severe loss|
|E · scope|One isolated instance|Limited group or event|All users or recurring|—|—|
|UC · ability to prevent|Simple prior choice|Deadline or extra steps|Explicitly mandatory|—|—|
|R · ability to undo|Full reversal|Delayed or partial recovery|Explicitly irreversible|—|—|

Add the four values once. Their caps already encode 40/20/20/20 weighting. 0 None, 1–3 Low, 4–6 Medium, 7–8 High, 9–10 Critical. Any X withholds the numeric score. Show the largest scored finding alongside unscored counts and incomplete status. No findings does not produce a zero. [Cross-check](CROSS-CHECK.md) can withhold a rating for a disputed category. For duplicate spans in one category, a conflict or dispute takes precedence. Otherwise prefer a scored finding, then a supported review when the values agree. Different quotes can still duplicate the same concern.

In the fictional demo, precise location history supports I4, every member each month supports E2, no opt-out supports UC2 and the inability to recall copies supports R2. Expected human vector PLSS:1.0/I:4/E:2/UC:2/R:2 = 10 Critical. Removing the deletion sentence should make R unknown if there is no other recovery evidence. These are labeling targets, not observed model results.

Reviewers should read clauses in context and record disagreements. Text matching establishes wording and proximity only. The model can still misunderstand a negation, select unrelated evidence or vary its assessment. The thresholds and weights need calibration. A score should never automatically decide consent.

## Implementation in v0.9.5

The PLSS scale remains 1.0. The implementation changes how the service establishes the four metric values. Qwen proposes a category and quote. A missing source quote still removes the finding. The service uses the original text and never awards points from a classifier probability.

* **Sales, sharing, renewals and arbitration** use `source_rules`. [The evidence module](../backend/evidence.py) looks for a practice sentence touching the verified quote or a connected qualification. It examines up to three following qualifying sentences within the evidence boundary. For each metric it keeps one unambiguous value from the recognized English phrases and a literal source span. It can fill a missing model value, replace a contradictory value, or abstain. A no-opt-out statement can support UC2. R needs separate meaning, such as a statement about recalling copies or refundability. A word like “binding” does not establish R.
* **Other categories** use `checked_model`. They retain the model's selections after matching text and proximity. A limited vocabulary check withholds reversal points when recovery wording is absent. A matched word can still be used incorrectly.
* **Reference examples** use a separate offline check for valid labels, exact wording and proximity. The API does not accept a reference-mode switch. The comparison script checks the complete category and metric vector for every finding, including multiplicity. A missed finding differs from a valid finding with an unknown score.

The rules recognize only a subset of English and of the rubric. They can miss paraphrases, attach related wording incorrectly, or misinterpret an amount, an opt-out or a negation. A priced recurring subscription can be treated as an ordinary charge even when the cost is significant for someone. The filter removes some unconditional refund promises, trials without charges and duplicate category/span pairs. Inspect the source around every decision and compare incomplete coverage separately. The explanation remains model-generated and may conflict with the evidence.

### Reproduce the fictional checks

Use the app environment and local Ollama with both model tags installed. Set `$base` to the parent directory of the prepared data. Each run writes new results. Run once per target file. The six original examples guided development. Do not report the results as population accuracy.

```powershell
$base = "$HOME\Documents\ChatGPT\Master of Data Science Roadmap"
$examples = "$base\PolicyLens-training-examples\examples.json"
$run = "$base\PolicyLens-ML\new_scan.json"
.\.venv\Scripts\python.exe -B -m unittest discover -v -s tests
.\.venv\Scripts\python.exe -B .\ml\check_scans.py --examples $examples --guided-only --out $run
.\.venv\Scripts\python.exe -B .\ml\compare_scores.py --examples $examples --runs $run --out "$base\PolicyLens-ML\new_comparison.csv"
```

The additional development cases are in `PolicyLens-ML/plss_variants.json`. Use a different run filename for each set. Real Philippine excerpts are separate and need independent human judgments and a reuse review before inclusion in any future training.

Severity band reference — [FIRST CVSS v4.0 specification, section 5](https://www.first.org/cvss/v4.0/specification-document).
