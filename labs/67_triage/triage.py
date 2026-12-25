"""실습 67. 남은 검토를 분류하고 허용된 요청의 접수 결과를 검증한다."""

from rule_replay.experiments.triage_inputs import Claim, Outcome, Plan, Read, Review


def plan_review(review: Review) -> Plan:
    """자동 복구 후보인지, 사유를 보존해 담당자에게 넘길지 정하세요."""
    raise NotImplementedError("실습 67 · plan_review")


def recover_once(review: Review, claim: Claim, read: Read) -> Outcome:
    """허용된 경우만 조건부 접수를 시도하고 원장 근거로 결과를 판단하세요."""
    raise NotImplementedError("실습 67 · recover_once")
