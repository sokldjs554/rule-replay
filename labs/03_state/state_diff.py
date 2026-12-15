"""실습 03 · 실행 기록과 외부 시스템에서 관찰한 증거를 비교한다."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Snapshot:
    run_id: str
    fields: dict[str, str]
    reads: tuple[str, ...] = ()
    effects: tuple[str, ...] | None = ()


@dataclass(frozen=True)
class StateDiff:
    missing_fields: tuple[str, ...] = ()
    unexpected_fields: tuple[str, ...] = ()
    changed_fields: tuple[str, ...] = ()
    forbidden_fields: tuple[str, ...] = ()
    reads_differ: bool = False
    missing_effects: tuple[str, ...] = ()
    extra_effects: tuple[str, ...] = ()
    effects_unknown: bool = False


def compare_state(
    expected: Snapshot,
    observed: Snapshot,
    forbidden: frozenset[str] = frozenset(),
) -> StateDiff:
    """입력과 결과의 계약은 README를 참고하세요."""
    raise NotImplementedError("실습 03 · compare_state를 작성하세요.")
