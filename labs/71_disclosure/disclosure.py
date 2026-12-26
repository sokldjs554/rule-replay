"""실습 71. 허용된 이관표와 세 관측 지점을 대조한다."""

from rule_replay.experiments.disclosure_inputs import Audit, Summary, Trace


def audit_disclosure(trace: Trace) -> Audit:
    """관측 지점별로 허용되지 않은 필드와 값을 찾고 사건 하나를 판정한다."""
    raise NotImplementedError


def summarize_disclosures(traces: tuple[Trace, ...]) -> Summary:
    """중복 사건을 거부하고 관측 지점 수와 사건 수를 구분해 집계한다."""
    raise NotImplementedError
