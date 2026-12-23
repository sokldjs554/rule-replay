"""실습 58 · 판정별 실패 유형과 수정 후보의 영향을 분석한다."""

from rule_replay.experiments.residual_inputs import Diagnosis, Summary, Trial
from rule_replay.experiments.retry_inputs import Scored


def diagnose(row: Scored) -> Diagnosis:
    """기존 판정의 유효성을 확인하고 관측 가능한 결과 한 가지를 반환한다."""
    raise NotImplementedError("실습 58-1 · 실패 유형 구분")


def audit_candidate(rows: tuple[Trial, ...]) -> Summary:
    """같은 주문의 두 판본을 연결해 수정 효과와 안전성을 평가한다."""
    raise NotImplementedError("실습 58-2 · 수정 후보 감사")
