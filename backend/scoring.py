"""PLSS draft 1.0. Only score findings with four grounded metric selections."""
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.evidence import ANCHOR, calibrate, conflicting_statement

ACTIONS = {
    "sale": "Check for a sale opt-out and which recipients keep copies.",
    "sharing": "Check who receives data and disable optional sharing.",
    "tracking": "Review tracking preferences before continuing.",
    "sensitive": "Check whether you can omit sensitive information.",
    "retention": "Check retention deadlines and deletion options.",
    "renewal": "Check the next billing date and cancellation deadline.",
    "fees": "Check the total cost, fees and refund conditions.",
    "license": "Check whether the license survives removal of your uploads.",
    "arbitration": "Look for exceptions and an opt-out deadline.",
    "changes": "Check how you will be notified of changes.",
    "training": "Check training preferences before uploading content.",
    "termination": "Check export and appeal options before relying on this service.",
    "deletion": "Check whether deletion covers backups and recipients.",
    "location": "Review location permissions and precision settings.",
    "refund": "Check exclusions and the refund window.",
}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Metric(Strict):
    points: int | None = Field(ge=0, le=2)
    evidence: str = Field(max_length=240)


class Impact(Metric):
    points: int | None = Field(ge=0, le=4)


class Finding(Strict):
    category: Literal[*ACTIONS]
    quote: str = Field(min_length=15, max_length=650)
    explanation: str = Field(min_length=3, max_length=400)
    I: Impact
    E: Metric
    UC: Metric
    R: Metric


class Review(Strict):
    findings: list[Finding] = Field(max_length=4)


# Nearby qualifiers (e.g. a cancellation deadline) can follow the quoted clause.
# Do not let unrelated sections supply a missing metric.
MARGIN = 160
PARAGRAPH = re.compile(r"\n[^\S\n]*\n")


def _excerpt(text: str, minimum: int) -> re.Pattern | None:
    """Allow only whitespace differences. Match all punctuation and case literally."""
    words = text.split()
    if len(" ".join(words)) < minimum:
        return None
    return re.compile(r"\s+".join(map(re.escape, words)))


def _context(source: str, start: int, end: int) -> tuple[int, int]:
    left, right = max(0, start - MARGIN), min(len(source), end + MARGIN)
    for boundary in PARAGRAPH.finditer(source, left, start):
        left = boundary.end()
    boundary = PARAGRAPH.search(source, end, right)
    if boundary:
        right = boundary.start()
    return left, right


def _verify_metric(metric: Metric, source: str, quote: re.Match, context: tuple[int, int]):
    """Check textual proximity only. Interpretations still need human review."""
    unknown = {"points": None, "evidence": ""}
    if metric.points is None:
        return {**unknown, "status": "unknown"}
    pattern = _excerpt(metric.evidence, 5)
    if not pattern:
        return {**unknown, "status": "missing"}
    for status, bounds in (("in_quote", quote.span()), ("nearby", context)):
        match = pattern.search(source, *bounds)
        if match:
            return {"points": metric.points, "evidence": match.group(), "status": status}
    return {**unknown, "status": "distant" if pattern.search(source) else "unmatched"}


def grade(finding: Finding, source: str, *, reference=False):
    """Offsets are Unicode code points within the submitted section, end exclusive."""
    pattern = _excerpt(finding.quote, 15)
    if not pattern:
        return None
    # If the clause repeats, require evidence to support a single occurrence.
    best = None
    best_count = -1
    for occurrence in pattern.finditer(source):
        context = _context(source, *occurrence.span())
        candidate = {
            name: _verify_metric(getattr(finding, name), source, occurrence, context)
            for name in ("I", "E", "UC", "R")
        }
        if not reference:
            candidate = calibrate(finding.category, source, occurrence.span(), context, candidate)
        supported = sum(item["points"] is not None for item in candidate.values())
        if supported > best_count:
            best = (occurrence, candidate)
            best_count = supported
        if supported == 4:
            break
    if best is None:
        return None
    quote, metrics = best
    conflict = None if reference else conflicting_statement(finding.category, source, quote.span())
    if conflict:
        metrics = {k: {"points": None, "evidence": "", "status": "conflict"} for k in metrics}
    values = [entry["points"] for entry in metrics.values()]
    score = None if None in values else sum(values)
    severity = "Unknown"
    if score is not None:
        severity = next(label for floor, label in [
            (9, "Critical"), (7, "High"), (4, "Medium"), (1, "Low"), (0, "None")
        ] if score >= floor)
    vector = "PLSS:1.0/" + "/".join(
        f"{key}:{item['points'] if item['points'] is not None else 'X'}"
        for key, item in metrics.items()
    )
    method = "reference" if reference else ("source_rules" if finding.category in ANCHOR else "checked_model")
    result = dict(assessment=method, category=finding.category, quote=quote.group(), explanation=finding.explanation,
                quote_start=quote.start(), quote_end=quote.end(),
                metrics=metrics, score=score, severity=severity, vector=vector,
                action=ACTIONS[finding.category])
    if conflict:
        result.update(conflicting_quote=conflict, action="Compare both statements and check who and what each covers.")
    return result
