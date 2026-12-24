"""실습 62. 두 함수의 본문을 직접 작성하세요. 요구사항은 README.md에 있습니다."""

from rule_replay.experiments.switch_inputs import Match, Stage, SwitchAudit, Table


def compare_stage(rows: tuple[Match, ...], stage: Stage) -> Table:
    """단계별로 두 모델의 쌍 정오표와 마감 후 오승인 건수를 반환하세요."""
    raise NotImplementedError("실습 62 · compare_stage")


def audit_switch(rows: tuple[Match, ...]) -> SwitchAudit:
    """요청별 차이가 해소된 단계, 최종 손익, 안전성을 구분하세요."""
    raise NotImplementedError("실습 62 · audit_switch")
