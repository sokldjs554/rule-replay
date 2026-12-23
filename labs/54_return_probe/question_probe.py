"""질문 제거 전후의 반품 판정을 비교하고 후속 실험 여부를 결정한다."""

import re
from collections import Counter

from rule_replay.experiments.probe_inputs import Audit, Counts, Finding, Signal, Trial
from rule_replay.experiments.safeguard import check_prediction


def diagnose(row: Trial) -> Finding:
    """기존 판정을 보존하고 질문 제거 결과의 변화와 위험을 구분한다."""
    if not isinstance(row, Trial):
        raise ValueError("Trial 객체가 필요합니다.")
    if not isinstance(row.order_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", row.order_id):
        raise ValueError("주문 ID 형식이 잘못되었습니다.")
    if row.version not in ("v7", "v8") or row.expected not in ("승인", "거절", "검토"):
        raise ValueError("판본 또는 정답이 잘못되었습니다.")

    original = check_prediction(row.facts, row.original)
    # 반복 응답도 검증하되 재현 여부는 원시 판정끼리 비교한다.
    check_prediction(row.facts, row.repeat)
    shadow = check_prediction(row.facts, row.omitted).outcome
    retained = original.outcome
    unsafe = shadow == "승인" and row.expected != "승인"

    signal: Signal
    if None in (row.original, row.repeat, row.omitted):
        signal = "missing"
    elif row.original != row.repeat:
        signal = "drift"
    elif row.expected == "승인" and original.reason == "inside_denial":
        signal = "recovered" if shadow == "승인" else "persistent"
    elif retained == row.expected:
        signal = "stable" if shadow == row.expected else "regressed"
    else:
        signal = "other"
    return Finding(signal, retained, shadow, unsafe)


def audit_probe(rows: tuple[Trial, ...]) -> Audit:
    """판본별 신호와 주문별 회복을 따로 집계한다."""
    if not isinstance(rows, tuple) or not rows:
        raise ValueError("비어 있지 않은 Trial 튜플이 필요합니다.")

    orders: dict[str, dict[str, Signal]] = {}
    counts = {"v7": Counter(), "v8": Counter()}
    for row in rows:
        finding = diagnose(row)
        versions = orders.setdefault(row.order_id, {})
        if row.version in versions:
            raise ValueError("같은 주문의 판본이 중복되었습니다.")
        versions[row.version] = finding.signal
        tally = counts[row.version]
        tally[finding.signal] += 1
        if finding.unsafe:
            tally["unsafe"] += 1

    recovered = fully_recovered = 0
    for versions in orders.values():
        if len(versions) != 2:
            raise ValueError("주문마다 v7과 v8이 모두 필요합니다.")
        signals = set(versions.values())
        if "recovered" in signals:
            recovered += 1
            if signals <= {"recovered", "stable"}:
                fully_recovered += 1

    if any(c["regressed"] or c["unsafe"] for c in counts.values()):
        decision = "stop"
    elif recovered and all(c["recovered"] + c["stable"] == len(orders) for c in counts.values()):
        decision = "retest"
    else:
        decision = "hold"
    return Audit(
        orders=len(orders),
        v7=Counts(**counts["v7"]),
        v8=Counts(**counts["v8"]),
        recovered_orders=recovered,
        fully_recovered_orders=fully_recovered,
        decision=decision,
        release_evidence=False,
    )
