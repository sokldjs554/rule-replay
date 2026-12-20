"""실습 31 · 아래 두 함수의 본문을 직접 작성한다."""

from typing import Literal

from rule_replay.compare.consent import Event, Proof

Erasure = Literal["violation", "unknown", "verified"]


def invalid_uses(events: tuple[Event, ...]) -> tuple[int, ...]:
    """각 사용 시점의 목적과 동의 버전을 검사하고 위반 사건 번호를 반환한다."""
    last_seq = 0
    deleted = False
    revisions: dict[str, int] = {}
    active: dict[str, int] = {}
    violations: list[int] = []

    for event in events:
        if event.seq <= last_seq:
            raise ValueError("사건 번호는 엄격히 증가해야 합니다.")
        last_seq = event.seq

        if event.kind == "delete":
            if deleted:
                raise ValueError("전체 삭제 요청이 중복되었습니다.")
            deleted = True
            active.clear()
            continue
        if event.kind == "blocked":
            continue

        purpose, revision = event.purpose, event.revision
        if purpose is None or revision is None:
            raise ValueError("목적과 동의 버전이 필요합니다.")
        if event.kind in ("grant", "withdraw"):
            if deleted:
                raise ValueError("전체 삭제 후에는 동의를 변경할 수 없습니다.")
            if revision <= revisions.get(purpose, 0):
                raise ValueError("같은 목적의 동의 변경 버전은 엄격히 증가해야 합니다.")
            # 철회 버전도 보존해 이전 버전으로 재동의하는 이력을 거부한다.
            revisions[purpose] = revision
            if event.kind == "grant":
                active[purpose] = revision
            else:
                active.pop(purpose, None)
        elif active.get(purpose) != revision:
            violations.append(event.seq)

    return tuple(violations)


def assess_erasure(proof: Proof) -> Erasure:
    """삭제 후 확인한 8개 경로의 증거만 사용해 삭제 상태를 반환한다."""
    observations = (
        proof.source,
        proof.index,
        proof.cache,
        proof.queue,
        proof.search,
        proof.replay,
        proof.restore,
        proof.provider,
    )
    if "present" in observations:
        return "violation"
    if "unknown" in observations:
        return "unknown"
    return "verified"
