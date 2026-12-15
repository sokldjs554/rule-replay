"""Synthetic inputs only. All costs and latencies are invented test values."""

from dataclasses import replace

import pytest
from ablation import Arm, Metrics, Run, compare

A = Run("a", "R10", 0, True, 100, 10)
B = Run("b", "R15", 0, False, 300, 90)
C = Run("c", "F48", 0, False, 200, 20)
BASE = Arm("replay", "v8", "p12", "basic", "m1", (A, B, C))
CANDIDATE = replace(
    BASE, model="m2", runs=(replace(C, success=True), B, replace(A, success=False))
)


def test_totals_include_failures_and_order_does_not_matter():
    result = compare(BASE, CANDIDATE)
    assert result.factor == "model"
    assert (result.pairs, result.families) == (3, 3)
    assert result.baseline == result.candidate == Metrics(1, 1 / 3, 600, 600.0, 90)
    assert result.delta == 0


def test_paired_sampling_uses_sorted_family_ids():
    result = compare(BASE, CANDIDATE, draws=10, seed=42)
    assert result.ci95 == pytest.approx((-2 / 3, 1 / 3))
    assert result == compare(
        BASE, replace(CANDIDATE, runs=CANDIDATE.runs[::-1]), draws=10, seed=42
    )


def test_repeats_stay_together():
    second = replace(A, repeat=1, success=False)
    result = compare(
        replace(BASE, runs=(A, second)),
        replace(CANDIDATE, runs=(A, replace(second, success=True))),
    )
    assert (result.pairs, result.families) == (2, 1)
    assert result.delta == 0.5 and result.ci95 == (0.5, 0.5)


def test_zero_success_has_no_cost_per_success():
    result = compare(replace(BASE, runs=(B,)), replace(CANDIDATE, runs=(B,)))
    assert result.candidate.per_success_microusd is None
    assert result.candidate.total_microusd == 300


def test_p95_nearest_rank():
    runs = tuple(replace(A, repeat=i, latency_ms=i) for i in range(1, 21))
    result = compare(replace(BASE, runs=runs), replace(CANDIDATE, runs=runs))
    assert result.baseline.p95_ms == 19


@pytest.mark.parametrize("factor", ["policy", "prompt", "retrieval", "model"])
def test_one_factor_in_an_offline_copy_of_live_records(factor):
    arm = replace(BASE, mode="live")
    assert compare(arm, replace(arm, **{factor: "other"})).factor == factor


@pytest.mark.parametrize(
    "candidate",
    [
        BASE,
        replace(CANDIDATE, prompt="p13"),
        replace(CANDIDATE, mode="live"),
        replace(CANDIDATE, runs=()),
        replace(CANDIDATE, runs=(A, B, B, C)),
        replace(CANDIDATE, runs=(A, B)),
        replace(CANDIDATE, runs=(A, B, replace(C, family="z"))),
        replace(CANDIDATE, runs=(A, B, replace(C, cost_microusd=-1))),
        replace(CANDIDATE, runs=(A, B, replace(C, latency_ms=-1))),
    ],
)
def test_invalid_comparisons(candidate):
    with pytest.raises(ValueError):
        compare(BASE, candidate)


def test_no_draws():
    with pytest.raises(ValueError):
        compare(BASE, CANDIDATE, draws=0)


def test_unequal_family_sizes_weight_each_run():
    # seed 42로 b와 a를 한 번씩 뽑으면 두 가족의 비율을 평균한 0이 아니라 1/3이다.
    rows = (
        replace(A, success=False),
        replace(A, case_id="R11", success=False),
        replace(B, success=True),
    )
    trial = tuple(replace(row, success=not row.success) for row in rows)
    result = compare(replace(BASE, runs=rows), replace(CANDIDATE, runs=trial), draws=1, seed=42)
    assert (result.pairs, result.families) == (3, 2)
    assert result.delta == pytest.approx(1 / 3)
    assert result.ci95 == pytest.approx((1 / 3, 1 / 3))


def test_negative_repeat_even_when_keys_match():
    # 양쪽 키가 일치해도 음수 반복 번호를 유효한 실행으로 받아들이면 안 된다.
    rows = (replace(A, repeat=-1),)
    with pytest.raises(ValueError):
        compare(replace(BASE, runs=rows), replace(CANDIDATE, runs=rows))
