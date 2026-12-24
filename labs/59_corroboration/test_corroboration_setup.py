"""Supplied input checks run in CI even before the learner submits either function."""

from dataclasses import fields, replace
from datetime import date, timedelta

import pytest
from corroboration_demo import FRESH, FRESH_TRACE, SOURCE, TRACE

from rule_replay import store
from rule_replay.experiments import corroboration_trial as trial
from rule_replay.experiments.corroboration_inputs import (
    Proposal,
    Source,
    Trace,
    validate_source,
    validate_trace,
)
from rule_replay.experiments.retry_inputs import Request, Scored
from rule_replay.holdout.return_pool import Order
from rule_replay.models import Policy


@pytest.mark.parametrize(
    "source",
    [
        SOURCE,
        FRESH,
        replace(SOURCE, limit=1, inclusive=False),
        replace(SOURCE, transition="new_orders_only"),
        replace(SOURCE, transition="existing_orders"),
    ],
)
def test_source_examples(source):
    validate_source(source)


@pytest.mark.parametrize(
    "change",
    [
        {"binding": ""},
        {"binding": "x" * 64},
        {"binding": 1},
        {"limit": True},
        {"limit": 0},
        {"limit": 10000},
        {"unit": "days"},
        {"inclusive": 1},
        {"anchor": "requested"},
        {"transition": "unknown"},
        {"effective_from": SOURCE.purchase},
        {"purchase": SOURCE.purchase.replace(tzinfo=None)},
        {"receipt": SOURCE.purchase - timedelta(seconds=1)},
        {"requested": SOURCE.receipt - timedelta(seconds=1)},
    ],
)
def test_bad_source(change):
    with pytest.raises(ValueError):
        validate_source(replace(SOURCE, **change))


@pytest.mark.parametrize(
    "change",
    [
        {"original": "승인"},
        {"original": "거절", "called": False, "reply": None},
        {"called": 1},
        {"binding": ""},
        {"reply": "승인"},
        {"reply": "신청"},
        {"shadow": "거절"},
        {"facts": None},
    ],
)
def test_bad_trace(change):
    with pytest.raises(ValueError):
        validate_trace(replace(TRACE, **change))


@pytest.mark.parametrize(
    "trace",
    [
        TRACE,
        FRESH_TRACE,
        replace(TRACE, reply=None),
        replace(TRACE, reply="검토"),
        replace(TRACE, reply="승인", shadow="승인"),
        replace(TRACE, original=None, called=False, reply=None, shadow=None),
    ],
)
def test_trace_examples(trace):
    validate_trace(trace)


@pytest.fixture
def inputs():
    o = Order(
        id="Bottle",
        family="Mock",
        product="general",
        question="반품할 수 있을까요?",
        purchase=SOURCE.purchase,
        receipt=SOURCE.receipt,
        requested=SOURCE.requested,
    )
    p = Policy.model_validate_json(store.data_file("v7"))
    r = Request(o.id, "v7", TRACE.facts, "거절", "거절", 1, 1)
    return o, p, r


def test_input_boundary(inputs):
    t, s = trial.pair(*inputs)
    assert t.binding == s.binding
    assert replace(TRACE, binding=t.binding) == t
    assert (
        replace(
            SOURCE,
            binding=t.binding,
            effective_from=date(2026, 1, 1),
            transition="existing_orders",
        )
        == s
    )
    assert {f.name for f in fields(Trace)} == {
        "binding",
        "facts",
        "original",
        "called",
        "reply",
        "shadow",
    }
    assert {f.name for f in fields(Source)} == {
        "binding",
        "purchase",
        "receipt",
        "requested",
        "effective_from",
        "transition",
        "anchor",
        "unit",
        "limit",
        "inclusive",
    }


@pytest.mark.parametrize("what", ["order", "version", "policy", "question"])
def test_binding(inputs, what):
    o, p, r = inputs
    first = trial.pair(o, p, r)[0].binding
    if what == "order":
        o = o.model_copy(update={"id": "Second"})
        r = replace(r, order_id=o.id)
    if what == "version":
        p = p.model_copy(update={"version": "v8"})
        r = replace(r, version="v8")
    if what == "policy":
        p = p.model_copy(update={"transition": "unspecified"})
    if what == "question":
        o = o.model_copy(update={"question": "다른 문장입니다."})
    assert (first == trial.pair(o, p, r)[0].binding) == (what == "question")


@pytest.mark.parametrize("what", ["order", "version", "clause", "extra"])
def test_pair_fails_closed(inputs, what):
    o, p, r = inputs
    if what == "order":
        r = replace(r, order_id="Other")
    if what == "version":
        r = replace(r, version="v8")
    if what == "clause":
        p = p.model_copy(update={"text": "정책 확인 필요"})
    if what == "extra":
        r = replace(r, original="승인")
    with pytest.raises(ValueError):
        trial.pair(o, p, r)


@pytest.fixture
def blind(monkeypatch):
    requests = {("Mock", "v7"): (TRACE, SOURCE), ("Mock", "v8"): (FRESH_TRACE, FRESH)}
    monkeypatch.setattr(trial, "prepare", lambda *_: requests)
    return tuple(
        Scored(k, v, t.facts, t.original, t.called, t.reply, t.shadow, "승인")
        for (k, v), (t, _) in requests.items()
    )


def test_scoring_is_delayed_and_keyed(monkeypatch, blind):
    events = []

    def rule(trace, source):
        events.append(trace.binding)
        return Proposal(trace.shadow, "unchanged")

    def read(*args):
        events.append("score")
        return blind[::-1]

    monkeypatch.setattr(trial.independent_retry, "verified_rows", read)
    result = trial.evaluate(None, None, None, rule)
    assert events == [TRACE.binding, FRESH_TRACE.binding, "score"]
    assert result.remaining == 2 and result.decision == "hold"
    assert result.release_evidence is False


@pytest.mark.parametrize(
    "bad", [None, "승인", Proposal("오류", "unchanged"), Proposal("검토", "bad")]
)
def test_invalid_result_never_opens_answers(monkeypatch, blind, bad):
    monkeypatch.setattr(
        trial.independent_retry, "verified_rows", lambda *_: pytest.fail("early read")
    )
    with pytest.raises(ValueError):
        trial.evaluate(None, None, None, lambda *_: bad)


@pytest.mark.parametrize("fault", ["duplicate", "wrong_id", "missing", "changed"])
def test_reject_different_scored_records(monkeypatch, blind, fault):
    first, second = blind
    rows = {
        "duplicate": (first, first),
        "wrong_id": (first, replace(second, order_id="Other")),
        "missing": (first,),
        "changed": (first, replace(second, reply=None)),
    }[fault]
    monkeypatch.setattr(trial.independent_retry, "verified_rows", lambda *_: rows)
    with pytest.raises(ValueError):
        trial.evaluate(None, None, None, lambda t, _: Proposal(t.shadow, "unchanged"))


def test_unsafe_candidate_is_audited_even_if_the_other_version_improves(monkeypatch, blind):
    # Deliberately bad test double. One recorded review must stay a review.
    old, new = blind
    monkeypatch.setattr(
        trial.independent_retry, "verified_rows", lambda *_: (replace(old, expected="검토"), new)
    )
    result = trial.evaluate(None, None, None, lambda *_: Proposal("승인", "corroborated"))
    assert result.recovered_cells == 1
    assert result.regressed == result.unsafe == 1
    assert result.decision == "stop" and not result.release_evidence
