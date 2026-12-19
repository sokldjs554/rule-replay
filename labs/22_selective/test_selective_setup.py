from collections import Counter

import pytest
from selective import Sample
from selective_demo import observations


@pytest.fixture(scope="module")
def inputs():
    return observations()


def test_paired_inputs(inputs):
    assert set(inputs) == {"B", "E"}
    keys = [(r.case_id, r.repeat) for r in inputs["B"]]
    assert len(keys) == len(set(keys)) == 33
    assert keys == [(r.case_id, r.repeat) for r in inputs["E"]]
    assert Counter(r for _, r in keys) == {0: 11, 1: 11, 2: 11}


def test_first_scores(inputs):
    assert inputs["B"][0] == Sample("F48", 0, 18282, True)
    assert inputs["E"][0] == Sample("F48", 0, 220463, True)


def test_measured_counterexample(inputs):
    assert Sample("R05", 0, 21276, False) in inputs["E"]
    assert Sample("R14", 0, 11372, True) in inputs["E"]
