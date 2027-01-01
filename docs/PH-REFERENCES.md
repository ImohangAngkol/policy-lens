# Philippine references in Policy Lens

**v0.9.5 · English policy text · Library edition PH-2027-01-01**

Open a finding in the toolbar popup and read the quote first. **Philippine reference** gives you one related provision to check, a brief paraphrase, a question to ask and a reminder about scope. Select the source link to open the published document. Search for the section number shown on the card.

For example, highlight the first paragraph of the [Fieldnote demo policy](http://127.0.0.1:8765/privacy). A sale finding about a member's precise location history may lead to **RA 10173, section 16(b)**. Check who receives the data and why. Compare this with the separate sentence denying sales of email addresses.

A match cannot establish whether the law applies or whether anyone breached it. A missing reference cannot establish compliance. Important exceptions, the parties' roles, jurisdiction, actual practices and other terms may be outside the passage. Consult the current primary text and seek qualified advice for legal decisions.

## What's in the library

The [local catalog](../backend/ph_references.json) contains 16 short notes with topic phrases, example questions and scope reminders. The sources were checked on 1 January 2027. The catalog is a limited snapshot without automatic updates.

| Published source | Sections to look up | Topics covered |
| --- | --- | --- |
| [Data Privacy Act of 2012 (RA 10173)](https://privacy.gov.ph/data-privacy-act/) | 3(l), 11(a), 11(d–f), 12, 13, 16(b), 21(a) | Sensitive information, proportionality, retention, processing basis, recipients, changed disclosures, transfers |
| [Data Privacy Act implementing rules](https://privacy.gov.ph/implementing-rules-regulations-data-privacy-act-2012/) | Rule VIII, 34(b) and 34(e) | Objections, blocking and erasure |
| [NPC Circular 2023-04 on consent (PDF)](https://privacy.gov.ph/wp-content/uploads/2023/11/NPC-Circular-No.-2023-04_Guidelines-on-Consent_07Nov2023.pdf) | 7–8, 13, 18 | Choice, withdrawal and profiling |
| [NPC Circular 2023-07 on legitimate interest (PDF)](https://privacy.gov.ph/wp-content/uploads/2024/01/NPC-Circular-No.-2023-07_Guidelines-on-Legitimate-Interest_13-December-2023.pdf) | 4–8 | Assessing legitimate interest |
| [Internet Transactions Act of 2023 (RA 11967)](https://lawphil.net/statutes/repacts/ra2023/ra_11967_2023.html) | 3, 20, 23(a) | Scope, remedies and displayed prices |
| [Consumer Act of the Philippines (RA 7394)](https://lawphil.net/statutes/repacts/ra1992/ra_7394_1992.html) | Article 50 | Potentially misleading representations in consumer sales |

For a renewal, a price reference prompts you to look for the cost. Automatic renewal alone does not establish deceptive pricing. For an arbitration clause, this edition has no entry.

## How it works

1. The existing local model reviews a section. The backend matches evidence, scores the clause and filters findings first.
2. [Cross-check](CROSS-CHECK.md) runs first when selected. A disputed finding or an apparent contradiction skips the reference step. [Local retrieval](../backend/legal.py) checks the category and wording in each remaining quote. It ranks matching English phrases by how specific they are in the catalog and gives priority to certain narrow topics. Only the highest ranked match appears. A short quote or unfamiliar phrasing can miss a useful provision.
3. When a section has matches, the same Qwen model can make one additional local request to adapt the questions using the notes and quotes. The service checks the response shape, wording and vocabulary. A failed check or timeout leaves a prepared question in place. The **AI review question** label distinguishes generated wording from a prepared **Review question**. Either can be a poor fit.
4. The catalog supplies every link, section, summary and scope reminder. The extension accepts only the six listed links. Opening a link contacts the publisher in a new tab. The reference lookup itself requires no request to a publisher. The extension asks for no additional site permissions.
5. Downloaded JSON keeps `ph_reference` on matched findings, including the entry ID, matched term, library edition and question source. `ph.matched` counts distinct matched findings and `ph.ms` records time for retrieval and questions. Report text can include private information.

This is a small retrieval-augmented generation (RAG) step for questions. It does not retrain Qwen. The existing topic hints and [PLSS calculation](PLSS.md) are separate. The score cannot rise or fall because of a reference.

## Settings

Normal startup with `.\start.cmd` enables local retrieval and Qwen questions. The extra model call can add time on long policies. For quicker scans, stop the old service and run the following in the project folder in PowerShell.

```powershell
$env:POLICY_LENS_PH = "guide"
.\start.cmd
```

Use `"0"` to disable the entire reference step. To restore default behavior, stop the service, run `Remove-Item Env:POLICY_LENS_PH` in the same shell if you set it there, and restart. Pair the extension again after a restart.

## Checking a change

Run these commands from the repository root after setup. The offline checks use Python and Node.js. They cover the 16 example matches, unsupported clauses, invented quotes, model and library failures, unchanged scoring, popup links and overlapping sections.

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests
node tests/test_topic_policy.js
```

The fixtures check expected behavior on invented passages. They cannot measure accuracy on the general population of websites. Before adding a new provision, check the current document, update the edition, add a positive and negative example, and review the link list in [toolbar.js](../extensions/toolbar.js).
