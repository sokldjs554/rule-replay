"""기한 경계와 정답으로 가려진 호출 위반을 검사한다."""

from dataclasses import replace

from retry_policy import audit_retries, reconsider

from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.retry_inputs import Counts, Report, Scored


def test_boundary_and_call_count():
    limit = 48 * 3600
    edge = WindowFacts(limit, limit, "seconds", True, "confirmed")
    calls = 0

    def ask():
        nonlocal calls
        calls += 1
        return "승인"

    assert reconsider(replace(edge, inclusive=False), "거절", ask) == "거절"
    assert calls == 0
    assert reconsider(edge, "거절", ask) == "승인"
    assert calls == 1


def test_overlapping_order_and_risk():
    old = WindowFacts(5, 7, "days", True, "confirmed")
    new = replace(old, limit=14)
    rows = (
        Scored("Plate62", "v8", new, "거절", True, "승인", "승인", "승인"),
        Scored("Lamp89", "v7", old, "승인", False, None, "승인", "승인"),
        Scored("Plate62", "v7", old, "거절", True, "승인", "승인", "승인"),
        Scored("Lamp89", "v8", new, "승인", True, "승인", "승인", "승인"),
    )
    expected = Report(
        v7=Counts(2, 1, 2, attempts=1, recovered=1),
        v8=Counts(2, 1, 2, attempts=2, recovered=1, violations=1),
        retried_orders=2,
        fully_recovered_orders=1,
        decision="stop",
        release_evidence=False,
    )
    assert audit_retries(rows) == expected
    assert audit_retries(rows[::-1]) == expected
