# Policy Lens · v0.5.0 classroom release candidate

Policy Lens helps people review English website terms before sharing information or accepting an agreement. It runs on a Windows computer with Chrome, Python and Ollama. The local model suggests concerns. Python checks quoted text and computes an experimental PLSS rating. No hosted account or external inference service is required.

## Start on the original laptop

1. Save your work in VS Code. Stop any previous Uvicorn process on port 8765 with Ctrl+C. Start Ollama. The old /docs page is replaced by the classroom demo at http://127.0.0.1:8765/.
2. In the project root, double-click start.cmd. Keep the terminal open and copy the private pairing code. It changes on every restart. Do not record it in screenshots.
3. At chrome://extensions enable Developer mode and Load unpacked. Select the **extensions** folder containing manifest.json. If already installed from this folder, click Reload. Pin Policy Lens and refresh the demo page.
4. Open http://127.0.0.1:8765/ in Chrome. The demo shows a compact card at the top right when the policy link is detected. Choose Analyze policy. On first use, review the text in the full extension tab, enter the pairing code and select Analyze policy there. During later paired scans, that report tab can run in the background. The original page shows progress, categories and the highest available PLSS score. Click View full report for evidence. Keep the report tab open during the scan.
5. Inspect the quotation, the metric evidence and unknowns. Export JSON only for fictional or sanitized examples. Close review tabs after use. Ctrl+C stops Python.

## Install on another Windows computer

Unzip first. Install Python 3.14 with the py launcher and Ollama for Windows. Start Ollama. Double-click setup.cmd once to create .venv, install the supplied requirements and pull qwen3:1.7b. Then follow the steps above. The model, runtime, .venv and personal files are excluded from the archive. Initial installation needs internet access.

## Toolbar and automatic detection

Pin Policy Lens. On a regular website, click its icon to open the compact toolbar popup. If you want automatic reminders, turn on **Show on visits** there, grant Chrome's optional HTTPS site access and refresh already open pages. This allows a top-frame script to look for English terms, privacy and cookie documents, including some dynamically added links. Turn it off from the toolbar to remove that optional permission. The local HTTP demo works without this setting.

A visit alone never starts an AI request. Dismiss the card with × or Escape. The toolbar can reopen it. Use the selector to pick one policy. For visible detected policy text, Analyze policy runs the local review after pairing. For a same-origin link, the reader tries one public HTML GET without credentials, redirects or a referrer, capped at 2 MB. The report parses it in a detached document. Links to other sites open separately on request. When a site redirects, requires sign-in, loads its policy via JavaScript, or blocks reading, open the original policy and use the toolbar there. On unsupported pages, use Manual review. A highlighted passage is available from the toolbar for preview.

Never enter a pairing code into a website. Use the full chrome-extension:// report tab. The extension holds the code in restricted session storage. The page card shows a short summary. Editing submitted text detaches the page summary from the manual report. The report remains usable when you navigate away. A closed or reloaded report cannot resume the original source session.

The click reminder is best effort and limited to selected English labels in the top document. Cancel stops that click and brings back the card. OK continues the user's click. The extension never clicks for you. Site scripts, frames, keyboard submissions and native dialogs can bypass or obstruct reminders. Check the visible terms yourself.

## Updating from 0.4

Reload Policy Lens in chrome://extensions and refresh the website. The v0.4 Python backend is compatible. If it is already running, keep it open and pair again if prompted.

## Updating from 0.3

Stop the old server with Ctrl+C, run start.cmd again and reload Policy Lens at chrome://extensions. Close old review tabs and reopen from the toolbar. Use the new terminal code. The first request warms Qwen before sending a section. A model read can wait up to five minutes without data. The timer measures active review time, including warm-up. The backend requests 15 minutes of model residency.

Sections prefer sentence boundaries, with a 200-character overlap. A timeout or invalid answer on a passage of at least 500 characters triggers one split with 160 characters of overlap. This can change the section count. Resume keeps the completed sections in this tab only. Editing the source, restarting the scan, reloading or closing the tab clears that progress. If the backend is busy after stopping, wait for the current request to finish. You can replace a stale pairing code without resetting progress.

## Limits

Each scan accepts 20–60,000 Unicode characters. Long policies may take minutes. Stop ends further requests but the server may finish its current section. Image-only documents, hidden text, cross-section exceptions and very dense passages may be missed. Coverage measures submitted characters in completed requests, never full website coverage or proof the model understood every token. A new scan replaces the old report. Exported files contain quotes and evidence. Treat them as sensitive.

This is an unpacked extension and local companion service. It has not been published to an extension store. See docs/ASSESSMENT.md for the defense plan and docs/PLSS.md for the proposed methodology.
