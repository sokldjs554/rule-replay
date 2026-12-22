"""실습 47 · 공개 데모의 응답과 연속 관측을 판정한다."""

import re

from rule_replay.showcase.delivery import MAX_ROUNDS, Decision, Probe, Reply, RoundResult
from rule_replay.showcase.inputs import FILES, Check

_RETRY_STATUSES = {None, 408, 425, 429, 500, 502, 503, 504}


def classify_round(probe: Probe) -> RoundResult:
    """파일별 차단과 재시도 사유를 보존하고 확인된 불일치를 우선한다."""
    if not isinstance(probe, Probe) or not isinstance(probe.replies, tuple):
        raise ValueError("Probe와 응답 튜플이 필요합니다.")
    if probe.parity is not None and not isinstance(probe.parity, Check):
        raise ValueError("빌드 대조 결과는 Check 또는 None이어야 합니다.")
    if not all(isinstance(r, Reply) and r.name in FILES for r in probe.replies):
        raise ValueError("허용된 파일의 Reply만 입력할 수 있습니다.")

    replies = sorted(probe.replies, key=lambda r: r.name)
    if tuple(r.name for r in replies) != FILES:
        raise ValueError("각 파일의 응답이 정확히 한 번씩 필요합니다.")

    blocked, retry = [], []
    for reply in replies:
        if reply.status in _RETRY_STATUSES:
            retry.append(reply.name)
        elif reply.status != 200 or not reply.media_ok or reply.body in ("changed", "oversize"):
            blocked.append(reply.name)
        elif reply.body == "unavailable":
            retry.append(reply.name)

    if blocked or (probe.parity is not None and not probe.parity.matches):
        state = "block"
    elif retry or probe.parity is None:
        state = "retry"
    else:
        state = "clean"
    return RoundResult(state, tuple(blocked), tuple(retry))


def summarize(history: tuple[Probe, ...]) -> Decision:
    """전체 이력을 검증하며 최초 차단 회차와 끝에서 이어진 성공 횟수를 기록한다."""
    if not isinstance(history, tuple) or not 1 <= len(history) <= MAX_ROUNDS:
        raise ValueError(f"관측 이력은 1~{MAX_ROUNDS}회 분량의 튜플이어야 합니다.")

    first_block = None
    streak = 0
    for number, probe in enumerate(history, start=1):
        result = classify_round(probe)
        if (
            not isinstance(probe.commit, str)
            or not re.fullmatch(r"[0-9a-f]{40}", probe.commit)
            or probe.commit != history[0].commit
        ):
            raise ValueError("모든 회차에 동일한 소문자 40자리 Git 커밋이 필요합니다.")
        streak = streak + 1 if result.state == "clean" else 0
        if result.state == "block" and first_block is None:
            first_block = number

    if first_block is not None:
        state = "blocked"
    elif streak >= 2:
        state = "verified"
    elif len(history) == MAX_ROUNDS:
        state = "inconclusive"
    else:
        state = "pending"
    return Decision(state, streak, first_block)
