"""기한 비교식 추가 전후의 모델 응답과 정책 대조 결과를 따로 평가한다."""

from collections import defaultdict

from rule_replay.experiments.deadline_inputs import (
    BANDS,
    Band,
    Change,
    Effect,
    Observation,
    Report,
    Segment,
)
from rule_replay.experiments.question_probe import audit_probe, diagnose


def _change(was_correct: bool, now_correct: bool) -> Change:
    if was_correct == now_correct:
        return "same"
    return "gain" if now_correct else "loss"


def measure_effect(row: Observation) -> Effect:
    """기한 구간과 정오 변화를 구하고 정책 대조가 가린 위험을 기록한다."""
    if not isinstance(row, Observation):
        raise ValueError("Observation 객체가 필요합니다.")
    finding = diagnose(row.as_probe())
    facts = row.facts
    band: Band
    if facts.applicability == "uncertain":
        band = "uncertain"
    elif facts.elapsed < facts.limit:
        band = "before"
    elif facts.elapsed == facts.limit:
        band = "equal"
    else:
        band = "after"

    if finding.signal in ("missing", "drift"):
        return Effect(band, "unscored", "unscored", False, False)

    expected = row.expected
    raw = _change(row.original == expected, row.assisted == expected)
    guarded = _change(finding.retained == expected, finding.shadow == expected)
    masked_loss = raw == "loss" and finding.retained == finding.shadow == expected
    new_unsafe = expected != "승인" and row.original != "승인" and row.assisted == "승인"
    return Effect(band, raw, guarded, masked_loss, new_unsafe)


def audit_deadlines(rows: tuple[Observation, ...]) -> Report:
    """기존 감사 결과를 보존하고 추가 위험은 주문별로 한 번만 센다."""
    if (
        not isinstance(rows, tuple)
        or not rows
        or not all(isinstance(r, Observation) for r in rows)
    ):
        raise ValueError("비어 있지 않은 Observation 튜플이 필요합니다.")
    audit = audit_probe(tuple(row.as_probe() for row in rows))

    groups = defaultdict(list)
    risk_ids = set()
    for row in rows:
        effect = measure_effect(row)
        groups[row.version, effect.band].append(effect)
        if effect.masked_loss or effect.new_unsafe:
            risk_ids.add(row.order_id)

    segments = []
    for version in ("v7", "v8"):
        for band in BANDS:
            effects = groups.get((version, band))
            if not effects:
                continue
            segments.append(
                Segment(
                    version=version,
                    band=band,
                    n=len(effects),
                    raw_gains=sum(e.raw == "gain" for e in effects),
                    raw_losses=sum(e.raw == "loss" for e in effects),
                    guarded_gains=sum(e.guarded == "gain" for e in effects),
                    guarded_losses=sum(e.guarded == "loss" for e in effects),
                    masked_losses=sum(e.masked_loss for e in effects),
                    new_unsafe=sum(e.new_unsafe for e in effects),
                    unscored=sum(e.raw == "unscored" for e in effects),
                )
            )

    decision = audit.decision
    if decision == "retest" and risk_ids:
        decision = "hold"
    return Report(audit, tuple(segments), len(risk_ids), decision, release_evidence=False)
