"""PLSS draft 1.0. Only score findings with four grounded metric selections."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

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


def grade(finding, source):
    quote = finding.quote.strip()
    if len(quote) < 15 or quote not in source:
        return None
    metrics = {}
    for name in ("I", "E", "UC", "R"):
        metric = getattr(finding, name)
        evidence = metric.evidence.strip()
        if metric.points is None or len(evidence) < 5 or evidence not in source:
            metrics[name] = {"points": None, "evidence": ""}
        else:
            metrics[name] = {"points": metric.points, "evidence": evidence}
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
    return dict(category=finding.category, quote=quote, explanation=finding.explanation,
                metrics=metrics, score=score, severity=severity, vector=vector,
                action=ACTIONS[finding.category])
