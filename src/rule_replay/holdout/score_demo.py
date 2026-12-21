"""Public example for changing two fictional predictions without changing their labels."""

from dataclasses import replace
from typing import Literal

from rule_replay.holdout.scoring import compare_fields, score
from rule_replay.holdout.trace_scoring import Finding, Score, Trial
from rule_replay.models import Contract

ROWS = (
    Trial("T1", "trip", "pending", "resolved"),
    Trial("C1", "uses", (2, 4), (4, 7), (2, 4, 7)),
    Trial("T2", "trip", "unknown", "unknown"),
    Trial("C2", "erasure", "verified", "verified"),
    Trial("C1", "erasure", "unknown", "verified"),
    Trial("T3", "trip", "resolved", None),
    Trial("C2", "uses", (), (), (1, 3)),
)


UsePrediction = Literal["partial", "exact", "empty", "missing"]
DeletionPrediction = Literal["verified", "unknown"]
USE_VALUES = {"partial": (4, 7), "exact": (2, 4), "empty": (), "missing": None}


class Demo(Contract):
    scope: Literal["public-exercise"] = "public-exercise"
    release_evidence: Literal[False] = False
    rows: tuple[Trial, ...]
    findings: tuple[Finding, ...]
    summary: Score


def demo(uses: UsePrediction, erasure: DeletionPrediction) -> Demo:
    changes = {("C1", "uses"): USE_VALUES[uses], ("C1", "erasure"): erasure}
    rows = tuple(
        replace(r, actual=changes.get((r.case_id, r.field), r.actual))
        for r in sorted(ROWS, key=lambda row: (row.case_id, row.field))
    )
    return Demo(rows=rows, findings=compare_fields(rows), summary=score(rows))
