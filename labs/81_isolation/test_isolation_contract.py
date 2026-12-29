"""Run explicitly until the submission is integrated."""

from dataclasses import replace

import pytest
from isolation import assess
from isolation_inputs import PLAN, Assessment, Probe

ROWS = tuple(Probe(case, 200, 404, 403, 404, False) for case in PLAN)


def modify(i, **changes):
    rows = list(ROWS)
    rows[i] = replace(rows[i], **changes)
    return tuple(rows)


def test_clean_permutation():
    assert assess(ROWS[::-1]) == Assessment("isolated")


@pytest.mark.parametrize("field", ["peer_read", "mixed_read", "peer_write"])
@pytest.mark.parametrize("code", [200, 204, 299])
def test_foreign_success(field, code):
    assert assess(modify(2, **{field: code})) == Assessment("exposed", (PLAN[2],))


@pytest.mark.parametrize(
    "changes",
    [
        {"own_read": 404},
        {"peer_read": 403},
        {"mixed_read": 404},
        {"peer_write": 503},
        {"mixed_read": None},
        {"changed": None},
        {"own_read": 201},
        {"peer_write": 300},
    ],
)
def test_insufficient_observation(changes):
    assert assess(modify(3, **changes)) == Assessment("inconclusive", gaps=(PLAN[3],))


def test_single_case_has_one_classification():
    assert assess(
        modify(5, own_read=None, peer_read=200, peer_write=202, changed=True)
    ) == Assessment("exposed", (PLAN[5],))


def test_all_cases_in_plan_order():
    rows = tuple(replace(r, peer_write=200) if i in (1, 6) else r for i, r in enumerate(ROWS))
    assert assess(rows[::-1]) == Assessment("exposed", (PLAN[1], PLAN[6]))


@pytest.mark.parametrize(
    "rows",
    [
        ROWS[:-1],
        ROWS + (ROWS[0],),
        ROWS[:-1] + (ROWS[0],),
        modify(2, case=("alpha", "alpha", "prompt")),
        modify(1, case=("beta", "alpha", "unknown")),
        modify(1, case=["alpha", "beta", "review"]),
        modify(1, peer_read=True),
        modify(1, changed=0),
        modify(1, mixed_read=99),
        modify(1, peer_write=600),
        modify(1, own_read=200.0),
        modify(0, changed=True)[:-1],
        list(ROWS),
        ROWS[:-1] + (None,),
    ],
)
def test_malformed_evidence(rows):
    with pytest.raises(ValueError):
        assess(rows)
