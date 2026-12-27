"""실습 73. 누락된 보고만 요청하고 원본의 최신 순번을 다시 확인한다."""

from rule_replay.experiments.handoff_backfill_inputs import Fetch, validate_patch, validate_request
from rule_replay.experiments.handoff_closure import resolve_history
from rule_replay.experiments.handoff_closure_inputs import Finding, History
from rule_replay.experiments.triage_inputs import Read


def missing_sequences(history: History, limit: int) -> tuple[int, ...] | None:
    """누락 건수가 한도 이내일 때만 빠진 순번을 오름차순으로 반환한다."""
    validate_request(history, limit)
    through = history.through
    if through is None:
        return None

    received = {update.seq for update in history.updates}
    if max(received, default=0) > through or through - len(received) > limit:
        return None

    # 한도 검사 후에는 순회 길이가 고유 수신 건수 + limit 이하로 제한된다.
    return tuple(seq for seq in range(1, through + 1) if seq not in received)


def restore_gap(history: History, limit: int, fetch: Fetch, read: Read) -> Finding:
    """누락 보고를 한 번에 보완하고 원본 순번이 유지된 경우에만 재판정한다."""
    validate_request(history, limit)
    if not callable(fetch) or not callable(read):
        raise ValueError("보고 원본과 주문 원장의 조회 함수가 필요합니다.")

    initial = resolve_history(history, read)
    if initial != Finding("unknown", "gap"):
        return initial

    missing = missing_sequences(history, limit)
    if missing is None:
        return Finding("unknown", "budget")

    try:
        patch = fetch(history.event.incident, missing)
    except TimeoutError:
        return Finding("unknown", "fetch_timeout")
    except BlockingIOError:
        return Finding("unknown", "fetch_locked")

    validate_patch(history, patch)
    if patch.through is None or patch.through != history.through:
        return Finding("unknown", "source_changed")
    requested = set(missing)
    if any(update.seq not in requested for update in patch.updates):
        return Finding("disputed", "unexpected")

    restored = History(history.event, history.through, history.updates + patch.updates)
    return resolve_history(restored, read)
