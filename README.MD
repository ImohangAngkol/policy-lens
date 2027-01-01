# Policy Lens

**Review website terms before you agree.** Policy Lens finds English policies and agreements in Chrome. Choose a document or highlight a passage, then check the local AI's findings against the quoted text. The entire review fits in the toolbar popup.

**v0.9.5** · ITE 185 classroom release candidate · Windows · Chrome Manifest V3 · FastAPI · Ollama

[Try the demo](#try-the-demo) · [Scan modes](#scan-modes) · [Local ML](docs/ML.md) · [Philippine references](docs/PH-REFERENCES.md) · [Scoring guide](docs/PLSS.md) · [Assessment plan](docs/ASSESSMENT.md)

## Updating from v0.9.2 or v0.9.3

Stop the old service and run `.\start.cmd` again. Reload Policy Lens at `chrome://extensions`, refresh the target page and pair using the new terminal code. No extra runtime packages are needed.

**v0.9.5 · Cross-check** is an optional third scan mode. The smaller model reads each section. The larger model checks selected findings against the same passage. When the second reader disputes a finding, its quote stays visible with the score withheld. See [how the two models work together](docs/CROSS-CHECK.md).

**v0.9.4 · Evidence checks** recognize short prices such as `₱99` and `$9`, skip some unconditional protections, and show both statements when a data sale or sharing clause appears to contradict another sentence.

**v0.9.3 · Philippine references** · Expand a finding in the popup to see a related Philippine provision, its source, a short explanation and a question to ask before agreeing. The [local library](docs/PH-REFERENCES.md) covers 16 topics across six sources. A reference requires a matching policy quote and category. It cannot create a finding or change a PLSS score. Legal applicability needs human review.

### Scan settings

**Topic hints** controls the suggestions sent to Qwen. **Balanced** suggests more topics. **Selective** requires agreement between the original and combined classifiers. **Original** skips the embedding model. Any choice still reviews the full submitted text. Your preference is saved in Chrome. Open **Scan details** for the actual topic model and any fallback.

The optional upgrade uses [MiniLM 22M](https://ollama.com/library/all-minilm:22m) locally. If the trained research weights are already installed, run `ollama pull all-minilm:22m` once if needed. For a fresh clone, [rebuild the two local artifacts](docs/ML.md#reproduce-on-windows) using the prepared data to enable the comparison. The core Qwen review also works without either artifact.

**Evidence checks** look for separate wording about impact, reach, prevention and reversal when assessing sales, sharing, renewals or arbitration. Open **Why this rating?** to inspect each excerpt. A missing metric keeps the total unknown. A statement that you cannot opt out does not establish that past harm cannot be reversed.

**Local topic suggestions** use supervised classifiers and clustering to give both Qwen models up to two topics to check per section. Open **Scan details** to see the suggestions. They provide no evidence or PLSS points. When the local research weights are absent or disabled, the regular Qwen review still works. The weights and source datasets stay outside Git. See [ML setup, results and limitations](docs/ML.md).

## Quick start on Windows

Install Chrome, Python 3.14 with the `py` launcher, and Ollama for Windows. Start Ollama. Initial setup downloads the packages and Fast Scan model. Local inference requires no cloud API key.

### 1. Get the project

If you downloaded a ZIP, extract it and open PowerShell in the folder containing `setup.cmd`. To clone with Git instead, run these commands.

```powershell
git clone https://github.com/ImohangAngkol/policy-lens.git
Set-Location policy-lens
```

### 2. Start the local service

```powershell
.\setup.cmd
.\start.cmd
```

Run [setup.cmd](setup.cmd) once. It creates `.venv`, installs [requirements.txt](requirements.txt) and downloads the Fast Scan model. On subsequent visits, start Ollama and run [start.cmd](start.cmd).

Keep the terminal open. It displays a **private pairing code** that changes each time the service starts. Enter it only in the popup opened from Chrome's Policy Lens toolbar icon. Keep it out of websites, screenshots and recordings. Press **Ctrl+C** in the terminal to stop the service.

### 3. Load the extension

1. Open `chrome://extensions` and enable **Developer mode**.
2. Choose **Load unpacked** and select the [extensions](extensions/) folder containing `manifest.json`.
3. Pin Policy Lens in Chrome's toolbar.

## Try the demo

Open the [fictional Fieldnote signup](http://127.0.0.1:8765/). The demo works without granting access to HTTPS sites. It creates no account and records no consent.

1. Click **Open Policy Lens** in the page reminder, or click the toolbar icon.
2. Choose the linked policy and **Fast Scan**. Enter the pairing code in the popup when prompted and choose **Scan policy**.
3. Close the popup if you like. The review continues while the same page stays open. Click the icon on that tab to see progress or use **Stop** and **Resume**.
4. Expand a finding to see its source quote, practical effect and PLSS evidence. Look for **Philippine reference** under the location sale. Follow the section link to check the source and compare it with the [demo policy](demo/privacy.html).
5. Download the JSON report if you need a record. Choose **New scan** to review another passage or change models.

Try **Cross-check** on the same passage and expand the location sale to see the second reader’s assessment. The fictional policy permits selling precise location history but explicitly rules out selling email addresses. Check whether the model distinguishes those statements. For the ₱250 monthly renewal, look for both the 48-hour cancellation deadline and the refund provision. These are evaluation targets. Actual model output can vary.

## Reviewing a website

- **On demand** — Click the toolbar icon on a supported page and choose one detected policy. To narrow the review, first highlight 20–60,000 characters of visible policy text on the page. Then open the popup and choose the selection.
- **On visits** — Enable **Show on visits** and grant optional HTTPS access. Refresh existing tabs. A small reminder appears when the detector finds policy content. A visit alone never starts inference. Turn the setting off to remove this optional access.
- **Linked policies** — For a public link on the same origin, the reader requests up to 2 MB of HTML without cookies, redirects or a referrer. If a link is external or cannot be read, **Open policy** lets you visit the original document in a new tab and keep your signup open. Click Policy Lens there to scan it. Scans never open a separate report tab.
- **Before agreement** — On supported English consent buttons, a reminder can interrupt the click. You still decide whether to agree. Embedded frames, native dialogs, keyboard submissions and custom controls may bypass detection.

**Save results before leaving.** Closing the popup preserves the current review. Navigating away, reloading the page, closing the tab or restarting the extension clears its temporary state. Policy Lens keeps no review history. The pairing code stays in extension session storage. Exported JSON contains quotations and evidence, so use fictional or sanitized documents for class.

## Scan modes

| Mode | Local Ollama model | When to use it |
| --- | --- | --- |
| **Fast Scan** | `qwen3:1.7b` | Start here for quick checks or limited memory. |
| **Deep Scan** | `qwen3:4b-instruct-2507-q4_K_M` | Compare a larger model on the same passage. It may take longer. |
| **Cross-check** | Both Qwen models in sequence | Inspect high, uncertain or qualified findings. The first 4B check can be slow. |

Fast Scan remains the default for a fresh installation. To add Deep Scan and Cross-check, run this once in PowerShell after setup.

```powershell
ollama pull qwen3:4b-instruct-2507-q4_K_M
```

The service can switch to the other installed model if the requested one is unavailable at startup. Some Deep Scan loading failures also allow fallback to Fast Scan. Check the actual model and fallback notice before comparing scores or timings. **Resume** keeps the prepared mode. If Cross-check starts with only one model installed, the popup reports the available single-model mode. A second-reader failure during a scan leaves the first pass visible with a warning.

## Understanding the score

The [backend](backend/main.py) asks Ollama for structured findings. The [scorer](backend/scoring.py) checks the quoted wording against the submitted text, allowing whitespace differences. Unmatched quotes are discarded. Additional checks remove exact duplicate findings, some renewal prices mislabeled as a second data sale, certain denial-only sections, some trials without automatic charges and standalone full-refund promises. Review the original text, especially qualifications in other sections.

**Policy Lens Severity Score (PLSS)** is an experimental per-clause rating inspired by CVSS severity bands. Both scan modes use the same [scoring rules](docs/PLSS.md).

| Metric | Points | Question |
| --- | --- | --- |
| Impact | 0–4 | How serious could the consequence be? |
| Exposure | 0–2 | Who is affected and how often? |
| User control | 0–2 | How difficult is it to prevent? |
| Irreversibility | 0–2 | How difficult is it to undo? |

Each metric requires evidence in the quote or within 160 characters of it, without crossing a blank paragraph. Any missing metric leaves the score **Unknown**. Otherwise, the four values add up to 0–10. The headline shows the highest scored finding. A dispute or an apparent contradiction also withholds a rating. Check unscored findings and incomplete coverage separately. Matching words can still be misinterpreted, and an empty result cannot establish safety.

## Troubleshooting

| What you see | What to do |
| --- | --- |
| No reminder or unsupported page | Use the toolbar icon on a regular website. Open the actual policy and highlight a readable passage. Chrome internal pages, hidden text and image-only documents may be inaccessible. |
| Pairing failed | Keep `start.cmd` running and enter the latest code in the toolbar popup. |
| Model unavailable | Start Ollama and check `ollama list` against the exact model tags above. |
| Paused or busy | Leave the source tab open. Wait for the outstanding request to finish, then choose **Resume**. |
| No Philippine reference | Some findings have no relevant entry. Check **Scan details** for disabled or unavailable lookup. For shorter scans, [use prepared questions](docs/PH-REFERENCES.md#settings). |
| Partial review | Check for truncated input, discarded quotes or a section that reached the finding limit. Highlight omitted passages separately and compare them with the original. |

Coverage counts only submitted characters successfully processed. Even 100% of a truncated excerpt leaves part of the original unread. Long documents can take minutes. Exceptions outside a section can change the meaning of a clause.

See the [assessment plan](docs/ASSESSMENT.md) for the threat model, validation procedures and AI assistance disclosure.
