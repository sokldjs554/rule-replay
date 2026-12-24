"""Expose the fixed paired comparison without order keys or model inference."""

from typing import Literal

from rule_replay.experiments import switch_trial
from rule_replay.experiments.boundary_report import Decisions, decisions
from rule_replay.experiments.model_switch import audit_switch
from rule_replay.experiments.switch_inputs import SwitchAudit
from rule_replay.models import Contract
from rule_replay.policy.document import digest

FINGERPRINT = "b24fc47ba5e2ab85f532e8d569f112eb06d4f8225ae6ed760b662c7d7df86929"


class Comparison(Contract):
    seconds: int
    reference: Decisions
    challenger: Decisions


class Report(Contract):
    dataset: Literal["model-switch-62"] = "model-switch-62"
    audit: SwitchAudit
    comparisons: tuple[Comparison, ...]
    release_evidence: Literal[False] = False


def replay() -> Report:
    rows = switch_trial.replay()
    return Report(
        audit=audit_switch(rows),
        comparisons=tuple(
            Comparison(
                seconds=row.reference.margin,
                reference=decisions(row.reference),
                challenger=decisions(row.challenger),
            )
            for row in sorted(rows, key=lambda row: row.reference.margin)
        ),
    )


def report() -> Report:
    result = replay()
    if digest(result.model_dump(mode="json")) != FINGERPRINT:
        raise ValueError("모델 교체 비교 결과가 고정 기록과 다릅니다.")
    return result


if __name__ == "__main__":
    print(report().model_dump_json(indent=2))
