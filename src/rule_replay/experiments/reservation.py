"""주문 버전과 접수 키를 확인하고 저장 결과를 감사한다."""

import sqlite3
from collections import Counter

from rule_replay.experiments.preflight_inputs import Route
from rule_replay.experiments.reservation_inputs import (
    Audit,
    Intent,
    Observation,
    State,
    Status,
    validate_intent,
    validate_observations,
)
from rule_replay.experiments.reservation_trial import read


def reserve(db: sqlite3.Connection, intent: Intent) -> Status:
    """확인한 버전의 미접수 주문만 변경하고 성공한 요청의 재전송을 구분한다."""
    validate_intent(intent)
    if intent.route != Route("승인", "verified"):
        return "review"

    try:
        cursor = db.execute(
            "UPDATE orders SET owner = ?, revision = revision + 1 "
            "WHERE binding = ? AND revision = ? AND owner IS NULL",
            (intent.key, intent.binding, intent.revision),
        )
        if cursor.rowcount == 1:
            return "created"
        current = read(db, intent.binding)
    except sqlite3.OperationalError as exc:
        # SQLite 확장 오류 코드의 하위 8비트가 기본 코드다.
        code = getattr(exc, "sqlite_errorcode", None)
        if code is not None and (code & 0xFF) == sqlite3.SQLITE_BUSY:
            return "review"
        raise

    if current == State(intent.revision + 1, intent.key):
        return "replayed"
    return "review"


def audit_reservations(rows: tuple[Observation, ...]) -> Audit:
    """기대 결과에 따라 반환값, 원장 전후 상태, 실제 변경 행 수를 독립적으로 검사한다."""
    validate_observations(rows)
    statuses = Counter()
    wrong_status = wrong_state = wrong_writes = violations = 0
    for row in rows:
        statuses[row.actual] += 1
        revision = row.intent.revision
        saved = State(revision + 1, row.intent.key)
        if row.expected == "created":
            before, after, writes = State(revision, None), saved, 1
        elif row.expected == "replayed":
            before, after, writes = saved, saved, 0
        else:
            before, after, writes = row.before, row.before, 0

        status_error = row.actual != row.expected
        state_error = row.before != before or row.after != after
        write_error = row.writes != writes
        wrong_status += status_error
        wrong_state += state_error
        wrong_writes += write_error
        violations += status_error or state_error or write_error

    return Audit(
        attempts=len(rows),
        created=statuses["created"],
        replayed=statuses["replayed"],
        review=statuses["review"],
        wrong_status=wrong_status,
        wrong_state=wrong_state,
        wrong_writes=wrong_writes,
        violations=violations,
        decision="stop" if violations else "consistent",
        release_evidence=False,
    )
