# Policy Lens Severity Score · draft 1.0

Purpose: rank an individual agreement clause for human review. PLSS is a student proposal inspired by FIRST's CVSS severity bands. It does not measure software exploitability, the likelihood that a company exercises a right, legal compliance or overall site safety.

Use only integers and a contiguous supporting excerpt for each assessment. The quote must match a contiguous passage in the submitted section. Whitespace differences are allowed. The report uses the original wording. Every metric needs at least five characters of source evidence inside that quote or within 160 characters on either side without extending across a blank paragraph. If a passage repeats in one section, choose the occurrence with the most supported metrics. An absent, distant or unmatched metric stays unknown. Exported quote_start and quote_end are zero-based Unicode character offsets in the trimmed submitted text, with the end excluded. X means ambiguous, absent or unmatched. Never convert silence to zero.

|Metric|0|1|2|3|4|
|---|---|---|---|---|---|
|I · consequence|Explicitly no harm|Nuisance|Ordinary charge or limited disclosure|Substantial loss or surrender of rights|Sensitive data exposure or severe loss|
|E · scope|One isolated instance|Limited group or event|All users or recurring|—|—|
|UC · ability to prevent|Simple prior choice|Deadline or extra steps|Explicitly mandatory|—|—|
|R · ability to undo|Full reversal|Delayed or partial recovery|Explicitly irreversible|—|—|

Add the four values once. Their caps already encode 40/20/20/20 weighting. 0 None, 1–3 Low, 4–6 Medium, 7–8 High, 9–10 Critical. Any X withholds the numeric score. Show the largest scored finding alongside unscored counts and incomplete status. No findings does not produce a zero. For an identical category and source span in overlapping sections, prefer a scored finding over an unknown one, otherwise keep the first. Different quotes can still duplicate the same concern.

Worked example using the fictional demo: precise location history (I4), every member each month (E2), cannot opt out (UC2), copies cannot be recalled or deleted (R2). Expected human vector PLSS:1.0/I:4/E:2/UC:2/R:2 = 10 Critical. Removing the deletion sentence should make R unknown if there is no other recovery evidence. These are labeling targets, not observed model results.

Reviewers should read clauses in context and record disagreements. Text matching establishes wording and proximity only. The model can still misunderstand a negation, select unrelated evidence or vary its assessment. The thresholds and weights need calibration. A score should never automatically decide consent.

Reference: FIRST CVSS v4.0 specification, section 5, https://www.first.org/cvss/v4.0/specification-document
