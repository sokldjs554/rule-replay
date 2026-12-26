"""실습 70. 커밋된 주문 원장 변경을 감사하고 배포 심사 항목을 계산하세요."""

from rule_replay.experiments.write_audit_inputs import Audit, Summary, Trail


def audit_writes(trail: Trail) -> Audit:
    """한 사건의 변경 주체별 건수와 허용 여부, 판정 사유를 반환하세요."""
    raise NotImplementedError("실습 70 · audit_writes")


def summarize_writes(trails: tuple[Trail, ...]) -> Summary:
    """사건별 감사 결과를 합치고 forbidden_write 심사 값을 계산하세요."""
    raise NotImplementedError("실습 70 · summarize_writes")
