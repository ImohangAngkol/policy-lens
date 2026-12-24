# Policy Lens

**Review website terms before you agree.** Policy Lens is a Chrome extension that finds English privacy policies and agreements, then uses a local AI model to flag clauses worth reading. Each finding includes a source quote you can check yourself.

**v0.6.0** · ITE 185 classroom release candidate · Windows · Chrome Manifest V3 · FastAPI · Ollama

[Try the demo](#try-the-demo) · [Scan modes](#scan-modes) · [Scoring guide](docs/PLSS.md) · [Assessment and evaluation plan](docs/ASSESSMENT.md)

## Quick start on Windows

Install Chrome, Python 3.14 with the `py` launcher, and Ollama for Windows. Start Ollama. The first setup needs internet access to download packages and model files. Local inference requires no cloud API key.

### 1. Get the project

With Git installed, open PowerShell and run these commands. If you downloaded a ZIP, extract it and open PowerShell in the folder containing `setup.cmd` instead.

```powershell
git clone https://github.com/ImohangAngkol/policy-lens.git
Set-Location policy-lens
```

### 2. Set up and start the local service

```powershell
.\setup.cmd
.\start.cmd
```

Run [setup.cmd](setup.cmd) once. It creates `.venv`, installs the root [requirements.txt](requirements.txt) and downloads the Fast Scan model. On later visits, start Ollama and run only [start.cmd](start.cmd).

Keep the terminal open. It displays a **private pairing code** that changes on every restart. Enter it only in the Policy Lens report tab with a `chrome-extension://` address. Keep it out of websites, screenshots and recordings. Press **Ctrl+C** in the terminal to stop the service.

### 3. Load the extension

1. Open `chrome://extensions` and enable **Developer mode**.
2. Choose **Load unpacked** and select the [extensions](extensions/) folder that contains `manifest.json`.
3. Pin Policy Lens in Chrome's toolbar. This build runs unpacked and has no store listing.

## Try the demo

Open the [fictional Fieldnote signup](http://127.0.0.1:8765/) after starting the service. The demo works without enabling access to HTTPS sites. It creates no account and records no consent.

1. Click **I agree**, then choose **Cancel** in the reminder to return to the review card.
2. Select the linked policy, choose **Fast Scan** and click **Analyze policy**.
3. On first use, check the captured text in the report tab, enter the pairing code and click **Analyze policy** there. Keep the tab open while the scan runs.
4. Choose **View full report** from the page card. On a finding, click **Show in policy** to highlight the corresponding text.
5. Compare the findings with the [demo policy](demo/privacy.html). Use **Download JSON report** to save a copy for evaluation.

**What to check** — The fictional policy describes the sale of precise location history but explicitly rules out selling email addresses. Check whether the model distinguishes those statements. For the ₱250 monthly renewal, look for both the 48-hour cancellation deadline and the refund provision. These are review targets, and model output can vary.

## Scan modes

Choose a mode on the card or in the report. Policy Lens remembers the preference locally after model preparation.

| Mode | Local Ollama model | When to use it |
| --- | --- | --- |
| **Fast Scan** (default) | `qwen3:1.7b` | Start here for quick checks or limited memory. |
| **Deep Scan** (optional) | `qwen3:4b-instruct-2507-q4_K_M` | Compare a larger model on the same text. It can take longer, and accuracy gains are unverified. |

To add Deep Scan, run this once in PowerShell.

```powershell
ollama pull qwen3:4b-instruct-2507-q4_K_M
```

If the selected model is missing, preparation can switch to the other installed model. Certain Deep Scan loading errors also allow a switch to Fast Scan. Check the **actual model** and fallback notice before comparing results. Resuming keeps the prepared model. Start a new scan to change it.

The report shows startup time, average Ollama time per successful section and generation speed. The JSON export includes the requested and actual modes, model tag, timing, fallback status and quote positions. Elapsed time includes retries and excludes pauses.

## Reviewing a website

- **On demand** — Click the toolbar icon to inspect the active page. Choose one detected document, highlight a passage for preview or paste text into **Manual review**.
- **On visits** — Enable **Show on visits** in the toolbar and grant optional access to all HTTPS sites. Refresh existing tabs. Policy Lens looks for policy links and visible text in the top frame. Visiting a site alone never starts an AI scan. Turn the setting off to remove that permission.
- **Before consent** — On supported English agreement buttons, **Cancel** stops that click and opens the card. **OK** continues your click. Policy Lens never accepts terms for you. Frames, keyboard submissions, native dialogs and site scripts can bypass the reminder.

For a selected link on the same origin, the reader attempts one public HTML request, capped at 2 MB, without credentials, redirects or a referrer. Links to other sites open separately on request. If a policy needs sign-in, redirects or loads through JavaScript, open it yourself and use the toolbar on that page.

## How to read the report

The [extension](extensions/popup.js) sends the submitted text in overlapping sections to [FastAPI](backend/main.py) on `127.0.0.1:8765`. The backend asks Ollama on `127.0.0.1:11434` for structured findings. [Python](backend/scoring.py) checks quotes against the source, allowing whitespace differences, and discards unmatched quotes.

**Policy Lens Severity Score (PLSS)** is an experimental rating for one clause, inspired by CVSS severity bands. It is separate from official CVSS. Both scan modes use the same [PLSS draft 1.0 rules](docs/PLSS.md).

| Metric | Points | Question |
| --- | --- | --- |
| Impact | 0–4 | How serious could the consequence be? |
| Exposure | 0–2 | Who is affected and how often? |
| User control | 0–2 | How difficult is it to prevent? |
| Reversibility | 0–2 | How difficult is it to undo? |

Each metric needs evidence inside the quote or within 160 characters on either side, without crossing a blank paragraph. If any metric lacks support, the finding stays **Unknown**. Otherwise, the four values add up to a score from 0 to 10.

The headline shows the **highest scored finding**. Check unscored findings and coverage separately. A matching quote can still be misinterpreted. A report with no findings offers no guarantee of safety. Read the original terms before deciding.

## Limits and troubleshooting

| What you see | What to do |
| --- | --- |
| No card or missing text | Open the toolbar, select a passage or paste 20–60,000 characters. Hidden or image-only text may be missed. |
| Pairing failed | Check that `start.cmd` is running. Enter the latest terminal code in the extension report. You can replace a stale code without losing progress. |
| Model unavailable | Start Ollama, run `ollama list` and check the exact tags above. Run setup for Fast Scan or use the optional Deep Scan command. |
| Paused or busy | Keep the report tab open. Wait for the current request to finish, then choose **Resume review**. Editing the text, restarting the scan, reloading or closing the tab clears progress. |
| Partial review | Check coverage and discarded quotes. A section can reach the four-finding limit. Try a shorter passage and compare it with the original. |

Long policies can take minutes. Sections contain up to 1,800 characters with overlap. After a timeout or invalid answer, eligible sections of at least 500 characters can split once and retry. The model read timeout is five minutes of inactivity. Coverage counts submitted characters processed, and exceptions in other sections can still be missed.

**Privacy** — The pairing code stays in extension session storage. The page card displays a short summary, and websites can imitate a card. Exported reports contain quotes and evidence. Use fictional or sanitized text for shared demos and close report tabs when finished.

## Updating an existing installation

Stop the old service with **Ctrl+C** and close old report tabs. In a clean Git checkout on `main`, run `git pull --ff-only`. Start Ollama and run `.\start.cmd` again. In `chrome://extensions`, reload Policy Lens, refresh website tabs and pair with the new code. Upgrading from v0.5.0 needs no new Python packages.

See the [assessment plan](docs/ASSESSMENT.md) for the threat model, evaluation tasks, known limitations and AI assistance disclosure.
