# Cross-check in Policy Lens v0.9.5

Choose **Cross-check** in the toolbar popup for a second opinion on selected findings. Choose **Fast Scan** for a single pass with the smaller Qwen model or **Deep Scan** to use the larger model throughout. Chrome remembers the chosen mode after pairing. Check the actual mode in the results.

## Try the demo

1. With Ollama running, start the backend and open the [fictional policy](http://127.0.0.1:8765/privacy).
2. Scan the policy with Cross-check and expand the location sale. Compare the quote, the review note and the PLSS evidence.
3. Inspect the monthly renewal. A clear ₱250 charge, recurring billing, a cancellation deadline and a full refund can support 5/10. A simple medium-rated finding can skip the second reader.
4. Open **Scan details** to compare initial model time and second-reader time. Download JSON to inspect the decisions. Results may vary.

## What the two models do

The 1.7B model proposes up to four findings per submitted section. The backend verifies each quote, checks the four PLSS metrics and filters unsupported findings. High or critical scores (7–10), unscored findings, and quotes with recognized qualifiers such as “unless” go to the local 4B model in one additional call per eligible section. A section without a candidate skips the call.

The reviewer gets the section and each selected category and quote. It sees no first-pass scores or explanations. It can return only a fixed label for each candidate. It cannot add a finding, supply a quote, choose a link or award points. The code checks the complete response before applying it.

| Decision | How the report treats it |
| --- | --- |
| Supported | Keep the initial rating, including any unknown metrics. Agreement concerns the category only. |
| Denied, wrong topic, or unclear | Keep the quote visible for a reader. Withhold the rating and the Philippine reference. |
| Unavailable | A failed, malformed or timed-out second pass leaves the first review in place with a warning. |

A reviewer can miss an exception. If it labels a quote with a recognized exception as a denial, the effective decision becomes unclear. In all scan modes a separate rule checks for opposing first-person statements about selling or sharing the same type of information in the section. A match shows both excerpts and withholds the score. The rule covers a few common English forms and can miss paraphrases or disagreements across sections.

The original vector remains available for inspection on a model dispute. Read `score`, `severity` and `verification.decision` before interpreting the vector. The per-finding `verification` object records the trigger, original score, original severity and reviewer model. When a rule overrides a decision, `model_decision` preserves the raw label. A source contradiction can independently mark the metrics unknown. A duplicate span cannot restore a disputed rating. Exported reports can contain private quotations.

## Hardware and fallback

Install both Ollama tags from the [scan mode table](../README.MD#scan-modes). If one is missing at startup, the extension can use the available single-model mode and displays the change. The first 4B load may take longer. Verification uses a 60-second read timeout. Stop can leave a local call finishing in the background.

By default only the second reader requests CPU inference. On the development laptop this kept the detector on the graphics card and avoided repeatedly loading the models between sections. The 4B model also needs system RAM. On hardware with more GPU memory, you can try automatic allocation in the current PowerShell session.

```powershell
$env:POLICY_LENS_REVIEWER = "auto"
.\start.cmd
```

Use `"cpu"` to restore the default before restarting. This setting applies only to the second reader. The normal Deep Scan uses Ollama's device selection.

## Reproduce the comparison

Run the offline tests and the optional local benchmark from the project folder. Use a new output folder on each run to keep past measurements.

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests
node tests/test_topic_policy.js
.\.venv\Scripts\python.exe -B ml\check_verification.py --out "$env:TEMP\policy-lens-review"
```

The script uses six fictional cases in [check_verification.py](../ml/check_verification.py). To include the original six classroom fixtures, append `--examples` followed by the path to your local `examples.json`. It writes `summary.csv` and `responses.json` for comparison. Section durations include topic analysis, local model calls and any reference questions. Startup is recorded separately in the terminal.

These examples helped develop the rules. A category match counts the retained categories, including disputed findings. This check cannot measure how often a model is correct on unfamiliar websites. Two related Qwen models can repeat the same error. Read the underlying clauses before deciding.
