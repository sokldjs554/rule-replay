"""실습 63. README.md에 따라 아래 두 함수와 필요한 import를 직접 작성하세요."""

from rule_replay.experiments.preflight_inputs import Audit, First, Read, Route, Trial


def preflight(first: First, read: Read) -> Route:
    """최초 응답을 정책과 대조하고 필요한 경우에만 원장을 한 번 조회하세요."""
    raise NotImplementedError("실습 63 · preflight")


def audit_preflight(rows: tuple[Trial, ...]) -> Audit:
    """정상 요청과 대조 기록을 분리하고 안전하게 생략 가능한 재질의만 집계하세요."""
    raise NotImplementedError("실습 63 · audit_preflight")
