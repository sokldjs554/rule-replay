"""실습 64. 두 함수의 요구사항과 입력 예시는 README.md를 참고하세요."""

import sqlite3

from rule_replay.experiments.reservation_inputs import Audit, Intent, Observation, Status


def reserve(db: sqlite3.Connection, intent: Intent) -> Status:
    """검증된 신청의 원장 버전과 접수 키를 확인하고 중복 접수를 막으세요."""
    raise NotImplementedError("실습 64 · reserve")


def audit_reservations(rows: tuple[Observation, ...]) -> Audit:
    """응답, 실제 원장 상태, 변경 횟수를 각각 확인하세요."""
    raise NotImplementedError("실습 64 · audit_reservations")
