# Policy Lens · v0.4.0 classroom release candidate

Policy Lens helps people review English website terms before sharing information or accepting an agreement. It runs on a Windows computer with Chrome, Python and Ollama. The local model suggests concerns. Python checks quoted text and computes an experimental PLSS rating. No hosted account or external inference service is required.

## Start on the original laptop

1. Save your work in VS Code. Stop any previous Uvicorn process on port 8765 with Ctrl+C. Start Ollama. The old /docs page is replaced by the classroom demo at http://127.0.0.1:8765/.
2. In the project root, double-click start.cmd. Keep the terminal open and copy the private pairing code. It changes on every restart. Do not record it in screenshots.
3. At chrome://extensions enable Developer mode and Load unpacked. Select the **extensions** folder containing manifest.json. If already installed from this folder, click Reload. Pin Policy Lens and refresh the demo page.
4. Open http://127.0.0.1:8765/ in Chrome. Click I agree and choose Cancel. The fictional signup should remain unchanged. Click the toolbar icon. Open the listed policy, then click the icon on that page. Check the captured text, paste the code and choose Analyze policy.
5. Inspect the quotation, the metric evidence and unknowns. Export JSON only for fictional or sanitized examples. Close review tabs after use. Ctrl+C stops Python.

## Install on another Windows computer

Unzip first. Install Python 3.14 with the py launcher and Ollama for Windows. Start Ollama. Double-click setup.cmd once to create .venv, install the supplied requirements and pull qwen3:1.7b. Then follow the steps above. The model, runtime, .venv and personal files are excluded from the archive. Initial installation needs internet access.

## On websites

Click the toolbar icon on a permitted page. Policy Lens discovers up to ten English policy links and captures your selection or the first main/article region, falling back to rendered page text. Check the destination domain before opening a link. Opening the policy and clicking the icon there selects the document for review. No linked documents are silently downloaded. The preview stays in the tab until you submit it. Avoid sending private account pages. For a different source, open a fresh review tab.

On ordinary sites the click reminder starts only after invoking the extension on that document. It ends on navigation or refresh. The demo enables it on load. It handles a small set of English button labels in the top frame. It cannot reliably pause every consent flow, including custom widgets, keyboard submissions, iframes and sites that suppress dialogs. It never accepts on its own. Always review the actual agreement.

## Updating from 0.3

Stop the old server with Ctrl+C, run start.cmd again and reload Policy Lens at chrome://extensions. Close old review tabs and reopen from the toolbar. Use the new terminal code. The first request warms Qwen before sending a section. A model read can wait up to five minutes without data. The timer measures active review time, including warm-up. The backend requests 15 minutes of model residency.

Sections prefer sentence boundaries, with a 200-character overlap. A timeout or invalid answer on a passage of at least 500 characters triggers one split with 160 characters of overlap. This can change the section count. Resume keeps the completed sections in this tab only. Editing the source, restarting the scan, reloading or closing the tab clears that progress. If the backend is busy after stopping, wait for the current request to finish. You can replace a stale pairing code without resetting progress.

## Limits

Each scan accepts 20–60,000 Unicode characters. Long policies may take minutes. Stop ends further requests but the server may finish its current section. Image-only documents, hidden text, cross-section exceptions and very dense passages may be missed. Coverage measures submitted characters in completed requests, never full website coverage or proof the model understood every token. A new scan replaces the old report. Exported files contain quotes and evidence. Treat them as sensitive.

This is an unpacked extension and local companion service. It has not been published to an extension store. See docs/ASSESSMENT.md for the defense plan and docs/PLSS.md for the proposed methodology.
