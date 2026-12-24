"""실습 59 · 원시 시각과 조항을 근거로 반복 거절을 다시 검증한다."""

from rule_replay.experiments.corroboration_inputs import Proposal, Source, Trace
from rule_replay.experiments.policy_focus import WindowFacts


def rebuild_window(source: Source) -> WindowFacts | None:
    """판본의 적용 가능성과 기한을 원자료에서 재구성한다."""
    raise NotImplementedError("실습 59-1 · 원자료에서 기한 복원")


def propose(trace: Trace, source: Source | None) -> Proposal:
    """근거가 일치하는 반복 거절에만 수정 후보를 제안한다."""
    raise NotImplementedError("실습 59-2 · 수정 범위와 근거 확인")
