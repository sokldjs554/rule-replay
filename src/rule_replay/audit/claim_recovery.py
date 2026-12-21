"""Compare an optional text-only interpreter on the public claim audit, in isolation."""

from collections.abc import Callable
from dataclasses import replace
from typing import Literal

from rule_replay import db, store
from rule_replay.audit import claims
from rule_replay.audit.detection import Detection, score_detection
from rule_replay.audit.korean_claims import recover_claim
from rule_replay.checks.answer import CheckedClaim
from rule_replay.checks.grounding import Claim
from rule_replay.models import Contract

Interpreter = Callable[[str], Claim]


class InterpretationKey(Contract):
    suite_digest: str
    model_digest: str
    expected: dict[str, Claim]


class Step(Contract):
    id: str
    text: str
    proposal: Claim | None
    before: CheckedClaim
    after: CheckedClaim | None


class Comparison(Contract):
    source: Literal["claim-audit-v1"] = "claim-audit-v1"
    release_evidence: Literal[False] = False
    suite_digest: str
    model_digest: str
    total: int
    before: Detection
    after: Detection | None
    reviewed: tuple[Step, ...]
    fixed: tuple[str, ...]
    regressed: tuple[str, ...]
    unresolved: tuple[str, ...]


class AuditReport(claims.Report):
    recovery: Comparison


def with_recovery(report: claims.Report) -> AuditReport:
    """Reuse a single audit run for the three original methods and the targeted recheck."""
    return AuditReport(**dict(report), recovery=compare(report, recover_claim))


def public_report() -> claims.Report:
    """Keep sandbox replays in a disposable database even when DATABASE_URL is set."""
    engine = db.make_engine("sqlite:///:memory:")
    try:
        db.metadata.create_all(engine)
        with engine.begin() as conn:
            store.seed(conn)
            return claims.run(conn)
    finally:
        engine.dispose()


def _matches(ref: claims.Reference, prediction: CheckedClaim) -> bool:
    return (
        ref.kind == prediction.kind
        and ref.label == prediction.label
        and (ref.start, ref.end) == (prediction.start, prediction.end)
        and set(ref.source_ids) == set(prediction.source_ids)
    )


def compare(report: claims.Report, interpret: Interpreter | None = None) -> Comparison:
    """Only re-interpret ambiguous spans. Grade against the same evidence as the baseline."""
    key = InterpretationKey.model_validate_json(store.data_file("claim_recovery_key"))
    targets = [r.reference.id for r in report.rows if r.predictions["hybrid"].kind == "ambiguous"]
    if (
        (report.suite_digest, report.model_digest) != (key.suite_digest, key.model_digest)
        or len(targets) != len(key.expected)
        or set(targets) != set(key.expected)
    ):
        raise ValueError("주장 사례, 분류기 또는 재검토 대상과 해석 정답표가 다릅니다.")

    reviewed, fixed, regressed, unresolved = [], [], [], []
    samples = []
    for row in report.rows:
        old = new = row.predictions["hybrid"]
        ref = row.reference
        interpreted = True
        if old.kind == "ambiguous":
            proposal = None
            text = row.answer[old.start : old.end]
            if interpret is not None:
                proposal = interpret(text)
                if not isinstance(proposal, Claim):
                    raise ValueError("해석 함수는 Claim을 반환해야 합니다.")
                if proposal.limit is not None and type(proposal.limit) is not int:
                    raise ValueError("기한은 정수여야 합니다.")
                new = claims.grade(proposal, old, row.evidence)
                # A wrong action can accidentally produce the right contradiction label.
                interpreted = proposal == key.expected[ref.id]
            reviewed.append(
                Step(
                    id=row.reference.id,
                    text=text,
                    proposal=proposal,
                    before=old,
                    after=None if interpret is None else new,
                )
            )

        if not interpreted or not _matches(ref, new):
            unresolved.append(ref.id)
            if _matches(ref, old):
                regressed.append(ref.id)
        elif not _matches(ref, old):
            fixed.append(ref.id)
        samples.append(
            replace(
                claims.sample(row, "hybrid"),
                predicted=new.label,
                predicted_span=(new.start, new.end),
                predicted_sources=new.source_ids,
            )
        )
    return Comparison(
        suite_digest=report.suite_digest,
        model_digest=report.model_digest,
        total=len(report.rows),
        before=report.metrics["hybrid"],
        after=None if interpret is None else score_detection(tuple(samples)),
        reviewed=tuple(reviewed),
        fixed=tuple(fixed),
        regressed=tuple(regressed),
        unresolved=tuple(unresolved),
    )
