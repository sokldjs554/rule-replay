"""CI exercises the supplied interfaces and evidence independently of the assignment."""

from dataclasses import replace

import pytest
from residual_demo import demo, example

from rule_replay.experiments import independent_retry as run
from rule_replay.experiments.residual_inputs import Trial, validate_prior, validate_trials


def test_sample():
    validate_trials(demo())
    validate_trials(demo()[::-1])
    assert [r.prior.shadow for r in demo()] == ["검토", "검토", "거절", "승인"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("version", "v6"),
        ("order_id", ""),
        ("order_id", "a " * 50),
        ("order_id", True),
        ("original", "검토"),
        ("original", "비정상"),
        ("called", 1),
        ("called", False),
        ("reply", "오류"),
        ("reply", "승인"),
        ("shadow", None),
        ("shadow", "오류"),
        ("expected", None),
    ],
)
def test_invalid_prior(field, value):
    bad = replace(demo()[0].prior, **{field: value})
    with pytest.raises(ValueError):
        validate_prior(bad)
    with pytest.raises(ValueError):
        validate_trials((Trial(bad, None), demo()[1]))


@pytest.mark.parametrize(
    "row",
    [
        None,
        replace(demo()[2].prior, reply="승인"),
        replace(demo()[0].prior, called=False, reply=None),
        replace(demo()[2].prior, called=True),
    ],
)
def test_reject_unrecorded_or_extra_call(row):
    with pytest.raises(ValueError):
        validate_prior(row)


@pytest.mark.parametrize("reply", [None, "승인", "거절", "검토"])
@pytest.mark.parametrize("version", ["v7", "v8"])
def test_valid_reply(reply, version):
    row = example("Box", version, 7, "거절", "승인", None, reply=reply)
    validate_prior(row.prior)
    assert row.prior.called


@pytest.mark.parametrize(
    "rows",
    [
        (),
        demo()[:-1],
        demo() + demo(),
        list(demo()),
        (None,),
        (replace(demo()[0], candidate="미정"), *demo()[1:]),
    ],
)
def test_invalid_collection(rows):
    with pytest.raises(ValueError):
        validate_trials(rows)


def test_risky_output_can_be_measured():
    validate_trials((replace(demo()[2], candidate="승인"), replace(demo()[3], candidate=None)))


def test_record_integrity(monkeypatch):
    monkeypatch.setattr(run.store, "data_file", lambda _: "{}")
    with pytest.raises(ValueError):
        run.report()


@pytest.mark.parametrize("v,correct,attempts", [("v7", 45, 3), ("v8", 44, 4)])
def test_aggregate(v, correct, attempts):
    data = run.report()
    assert data["release_evidence"] is data["audit"]["release_evidence"] is False
    assert data["audit"]["decision"] == "hold"
    metrics = data["metrics"][v]
    assert metrics["before_correct"] == correct
    assert metrics["after_correct"] == 46
    assert data["audit"][v]["attempts"] == attempts
    for key in ("strata", "prior", "v8_profile"):
        assert tuple(map(sum, zip(*metrics[key].values(), strict=True))) == (48, correct, 46)


def test_private_input_required(tmp_path):
    with pytest.raises((ValueError, OSError)):
        run.verified_rows(tmp_path, tmp_path / "missing", tmp_path)
