from dataclasses import FrozenInstanceError

import pytest
from detection_demo import observations


@pytest.fixture(scope="module")
def inputs():
    return observations()


def test_same_claims(inputs):
    assert set(inputs) == {"rules", "model", "hybrid"}

    def references(rows):
        return [(r.id, r.expected, r.completed, r.expected_span, r.expected_sources) for r in rows]

    assert (
        references(inputs["rules"]) == references(inputs["model"]) == references(inputs["hybrid"])
    )
    assert len({r.id for r in inputs["rules"]}) == len(inputs["rules"]) == 26


def test_fixed_sample(inputs):
    with pytest.raises(FrozenInstanceError):
        inputs["hybrid"][0].id = "other"


def test_observed_difference(inputs):
    row = next(r for r in inputs["model"] if r.id == "C06")
    assert row.expected == "contradicted" and row.predicted == "supported" and row.completed
    assert next(r for r in inputs["hybrid"] if r.id == "C06").predicted == "contradicted"
