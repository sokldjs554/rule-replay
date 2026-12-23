"""실습 57 · 과거 정책 입력과 새 평가 후보의 수치 조건을 비교한다."""

from rule_replay.holdout.retry_pool import Candidate, Exposure, Profile, Report
from rule_replay.holdout.retry_protocol import QUOTA


def classify_exposure(history: tuple[Profile, ...], target: Profile) -> Exposure:
    """한 주문의 두 판본이 과거 어느 범위에서 등장했는지 구분한다."""
    raise NotImplementedError("실습 57-1 · 판본별 조건 비교")


def audit_holdout(
    history: tuple[Profile, ...], candidates: tuple[Candidate, ...], quota: int = QUOTA
) -> Report:
    """구간별 조건 분포와 분리 검사 결과로 독립 검토 가능 여부를 판정한다."""
    raise NotImplementedError("실습 57-2 · 평가 표본 감사")
