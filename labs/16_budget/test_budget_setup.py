from dataclasses import FrozenInstanceError

import pytest
from budget import Budget
from budget_demo import EVENTS, PLAN

from rule_replay.experiments.quote import estimate


def test_example_quote():
    quote = estimate(PLAN)
    assert quote.mode == "estimate-only"
    assert (quote.cases, quote.max_calls, quote.max_microusd) == (11, 132, 396_000)


@pytest.mark.parametrize("value,field", [(EVENTS[0], "job"), (Budget(0, 0, 0, 0, True), "spent")])
def test_inputs_and_result_are_frozen(value, field):
    with pytest.raises(FrozenInstanceError):
        setattr(value, field, 1)
