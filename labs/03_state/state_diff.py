"""실습 03 · 실행 기록과 외부 시스템에서 관찰한 증거를 비교한다."""

from collections import Counter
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
    if expected.effects is None:
        raise ValueError("기대 상태에는 외부 저장 결과가 필요합니다.")
    expected_keys = expected.fields.keys()
    observed_keys = observed.fields.keys()
    if expected_keys & forbidden:
        raise ValueError("기대 상태에 금지된 필드가 있습니다.")

    changed = {
        key
        for key in expected_keys & observed_keys
        if expected.fields[key] != observed.fields[key]
    }

    missing: tuple[str, ...] = ()
    extra: tuple[str, ...] = ()
    if observed.effects is not None:
        required = Counter(expected.effects)
        recorded = Counter(observed.effects)
        missing = tuple(sorted((required - recorded).elements()))
        extra = tuple(sorted((recorded - required).elements()))

    return StateDiff(
        missing_fields=tuple(sorted(expected_keys - observed_keys)),
        unexpected_fields=tuple(sorted(observed_keys - expected_keys - forbidden)),
        changed_fields=tuple(sorted(changed)),
        forbidden_fields=tuple(sorted(observed_keys & forbidden)),
        reads_differ=Counter(expected.reads) != Counter(observed.reads),
        missing_effects=missing,
        extra_effects=extra,
        effects_unknown=observed.effects is None,
    )
