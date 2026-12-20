"""실습 31 · 아래 두 함수의 본문을 직접 작성한다."""

from typing import Literal

from rule_replay.compare.consent import Event, Proof

Erasure = Literal["violation", "unknown", "verified"]


def invalid_uses(events: tuple[Event, ...]) -> tuple[int, ...]:
    """각 사용 시점의 목적과 동의 버전을 검사하고 위반 사건 번호를 반환한다."""
    raise NotImplementedError("실습 31 · invalid_uses")


def assess_erasure(proof: Proof) -> Erasure:
    """삭제 후 확인한 8개 경로의 증거만 사용해 삭제 상태를 반환한다."""
    raise NotImplementedError("실습 31 · assess_erasure")
