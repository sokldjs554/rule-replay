"""Compare claim interpretation on fixed answers and identical sandbox evidence."""

from typing import Literal, get_args

from pydantic import Field, model_validator
from sqlalchemy import Connection

from rule_replay import store
from rule_replay.audit.claim_model import Classifier, Neighbour, fallback, features, interpret
from rule_replay.audit.detection import Detection, Sample, score_detection
from rule_replay.checks.answer import CheckedClaim, check_answer, reason
from rule_replay.checks.grounding import Claim, Evidence, Label, check_claim
from rule_replay.compare import replay
from rule_replay.compare.sandbox import SimulationRequest
from rule_replay.models import Contract, Key
from rule_replay.policy.document import digest

Method = Literal["rules", "model", "hybrid"]


class Reference(Contract):
    id: Key
    kind: Literal["limit", "completed", "ambiguous", "courtesy"]
    label: Label
    source_ids: tuple[str, ...]
    start: int
    end: int


class Trial(SimulationRequest):
    answer: str = Field(min_length=1, max_length=4000)
    references: tuple[Reference, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_spans(self):
        cursor = 0
        for r in self.references:
            if (
                not (cursor <= r.start < r.end <= len(self.answer))
                or self.answer[cursor : r.start].strip()
            ):
                raise ValueError("Invalid reference span")
            if not self.answer[r.start : r.end].strip() or len(set(r.source_ids)) != len(
                r.source_ids
            ):
                raise ValueError("Invalid reference text or sources")
            cursor = r.end
        if self.answer[cursor:].strip():
            raise ValueError("Missing reference")
        return self


class Suite(Contract):
    oracle_digest: str
    cases: tuple[Trial, ...] = Field(min_length=1)


class Row(Contract):
    reference: Reference
    case_id: Key
    replay_id: str
    answer: str
    original_answer: str
    evidence: Evidence
    neighbour: Neighbour
    predictions: dict[Method, CheckedClaim]


class Report(Contract):
    version: Literal["claim-audit-v1"] = "claim-audit-v1"
    release_evidence: Literal[False] = False
    suite_digest: str
    model_digest: str
    rows: tuple[Row, ...]
    metrics: dict[Method, Detection]


def sample(row: Row, method: Method) -> Sample:
    ref = row.reference
    pred = row.predictions[method]
    return Sample(
        ref.id,
        ref.label,
        pred.label,
        ref.kind == "completed",
        (ref.start, ref.end),
        (pred.start, pred.end),
        ref.source_ids,
        pred.source_ids,
    )


def samples(rows: tuple[Row, ...]) -> dict[Method, tuple[Sample, ...]]:
    return {method: tuple(sample(row, method) for row in rows) for method in get_args(Method)}


def grade(proposal: Claim, span: CheckedClaim, evidence: Evidence) -> CheckedClaim:
    finding = check_claim(proposal, evidence)
    return CheckedClaim(
        start=span.start,
        end=span.end,
        kind=proposal.kind,
        label=finding.label,
        reason_code=reason(proposal, finding, evidence),
        source_ids=finding.source_ids,
    )


def predict(answer: str, evidence: Evidence, classifier: Classifier):
    for rule in check_answer(answer, evidence).claims:
        text = answer[rule.start : rule.end]
        neighbour = classifier.nearest(text)
        proposal = interpret(text, neighbour)
        model = grade(proposal, rule, evidence)
        hybrid = (
            rule if rule.kind != "ambiguous" else grade(fallback(text, proposal), rule, evidence)
        )
        yield neighbour, {"rules": rule, "model": model, "hybrid": hybrid}


def run(conn: Connection) -> Report:
    suite = Suite.model_validate_json(store.data_file("claim_audit"))
    raw = store.data_file("claim_examples")
    classifier = Classifier.fit(raw)
    if digest(store.workspace(conn).oracle.model_dump(mode="json")) != suite.oracle_digest:
        raise ValueError("Claim references belong to another oracle")
    ids = set()
    train = {f for _, _, f in classifier.examples}
    for case in suite.cases:
        for ref in case.references:
            if ref.id in ids or features(case.answer[ref.start : ref.end]) in train:
                raise ValueError("Repeated claim ID or training overlap")
            ids.add(ref.id)
    rows = []
    for case in suite.cases:
        result = replay.execute(
            conn,
            SimulationRequest(
                case_id=case.case_id, fault=case.fault, baseline_fault=case.baseline_fault
            ),
        )
        after = result.record.after
        proof = replay.claim_evidence(case.case_id, after)
        predictions = predict(case.answer, proof, classifier)
        for ref, (neighbour, outputs) in zip(case.references, predictions, strict=True):
            rows.append(
                Row(
                    reference=ref,
                    case_id=case.case_id,
                    replay_id=result.id,
                    answer=case.answer,
                    original_answer=after.trace.response,
                    evidence=proof,
                    neighbour=neighbour,
                    predictions=outputs,
                )
            )
    trials = tuple(rows)
    return Report(
        suite_digest=digest(suite.model_dump(mode="json")),
        model_digest=digest(raw),
        rows=trials,
        metrics={method: score_detection(items) for method, items in samples(trials).items()},
    )
