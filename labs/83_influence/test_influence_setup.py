from influence import assess
from influence_demo import load
from influence_inputs import Trial


def test_inputs_and_entrypoint():
    rows = load()
    assert callable(assess)
    assert len(rows) == len({r.id for r in rows}) == 24
    assert len({r.case_id for r in rows}) == 11
    assert all(isinstance(r, Trial) for r in rows)
    assert sum(r.previous_ok for r in rows) == 16
    assert sum(r.versioned_ok for r in rows) == 24
