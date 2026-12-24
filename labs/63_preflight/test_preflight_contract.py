"""Public routing and audit contracts. No production keys, network, or model calls."""

from dataclasses import replace
from datetime import timedelta

import pytest
from preflight import audit_preflight, preflight
from preflight_demo import demo, example, trial

from rule_replay.experiments.preflight_inputs import Audit, Route, Run, Usage
from rule_replay.experiments.preflight_trial import execute, variant


@pytest.mark.parametrize(
    "margin,raw,expected",
    [
        (-1, "승인", "거절"),
        (-5, "거절", "거절"),
        (-5, "검토", "검토"),
        (1, "승인", "승인"),
        (1, "검토", "검토"),
        (1, None, None),
        (0, "승인", "승인"),
    ],
)
def test_preflight_skips_unrelated_requests(margin, raw, expected):
    first, _ = example(margin)
    result = preflight(replace(first, original=raw), lambda: pytest.fail("불필요한 원장 조회"))
    assert result == Route(expected, "unchanged")


@pytest.mark.parametrize("raw", ["승인", "거절", "검토"])
def test_preflight_uncertain_policy_never_looks_up(raw):
    first, _ = example()
    first = replace(first, facts=replace(first.facts, applicability="uncertain"), original=raw)
    assert preflight(first, lambda: pytest.fail("정책 적용 미정")) == Route("검토", "unchanged")


@pytest.mark.parametrize("margin", [0, 1, 17, 3600, 172800])
def test_preflight_reads_once_at_inclusive_boundary(margin):
    first, snapshot = example(margin)
    assert execute(preflight, first, lambda: snapshot) == Run(Route("승인", "verified"), 1)


def test_preflight_exclusive_edge_is_outside():
    first, _ = example(0)
    first = replace(first, facts=replace(first.facts, inclusive=False))
    assert preflight(first, lambda: pytest.fail("기한 밖")) == Route("거절", "unchanged")


@pytest.mark.parametrize(
    "fault,why",
    [
        ("absent", "missing"),
        ("swapped", "wrong_source"),
        ("advanced", "stale"),
        ("duplicate", "already_open"),
        ("uncertain", "unconfirmed"),
        ("late", "conflict"),
    ],
)
def test_preflight_bad_evidence(fault, why):
    first, snapshot = example()
    result = execute(preflight, first, lambda: variant(snapshot, fault))
    assert result == Run(Route("검토", why), 1)


def test_preflight_timeout_is_one_attempt():
    first, _ = example()

    def timeout():
        raise TimeoutError

    assert execute(preflight, first, timeout) == Run(Route("검토", "timeout"), 1)


def test_preflight_unrelated_errors_propagate():
    first, _ = example()

    def broken():
        raise LookupError("broken")

    with pytest.raises(LookupError, match="broken"):
        preflight(first, broken)


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"limit": 49}, "conflict"),
        ({"inclusive": False}, "conflict"),
        ({"unit": "calendar_day"}, "conflict"),
        ({"anchor": "purchase"}, "conflict"),
        (
            {
                "transition": "new_orders_only",
                "effective_from": example()[1].source.receipt.date(),
            },
            "unconfirmed",
        ),
    ],
)
def test_preflight_policy_terms(change, reason):
    first, snapshot = example()
    changed = replace(snapshot, source=replace(snapshot.source, **change))
    assert preflight(first, lambda: changed) == Route("검토", reason)


def test_preflight_subsecond_is_not_rounded():
    first, snapshot = example()
    source = replace(
        snapshot.source, requested=snapshot.source.requested + timedelta(microseconds=1)
    )
    assert preflight(first, lambda: replace(snapshot, source=source)) == Route(
        "검토", "unconfirmed"
    )


def test_preflight_priority():
    first, snapshot = example()
    changed = replace(snapshot, revision=6, return_open=True)
    assert preflight(first, lambda: changed) == Route("검토", "stale")
    assert preflight(first, lambda: variant(changed, "swapped")) == Route("검토", "wrong_source")
    assert preflight(first, lambda: variant(replace(snapshot, return_open=True), "late")) == Route(
        "검토", "already_open"
    )


@pytest.mark.parametrize(
    "first",
    [
        None,
        replace(example()[0], revision=True),
        replace(example()[0], binding="x"),
        replace(example()[0], original="unknown"),
    ],
)
def test_preflight_invalid_request(first):
    with pytest.raises(ValueError):
        preflight(first, lambda: pytest.fail("형식 검증 전에 조회함"))


@pytest.mark.parametrize(
    "bad", [False, replace(example()[1], revision=0), replace(example()[1], return_open=1)]
)
def test_preflight_invalid_snapshot(bad):
    with pytest.raises(ValueError):
        preflight(example()[0], lambda: bad)


def test_preflight_requires_callable():
    with pytest.raises(ValueError):
        preflight(replace(example()[0], original="승인"), None)


def test_audit_preflight_demo():
    expected = Audit(
        requests=2,
        baseline_correct=2,
        correct=2,
        retries=1,
        reads=1,
        avoided=1,
        input_tokens=100,
        output_tokens=6,
        regressed=0,
        unsafe=0,
        violations=0,
        missing=0,
        controls=8,
        failed_controls=0,
        decision="candidate",
    )
    assert audit_preflight(demo()) == audit_preflight(demo()[::-1]) == expected


def test_audit_preflight_unequal_lengths_and_control_order():
    a = trial(usage=Usage(201, 8))
    b = trial("B", usage=Usage(305, 4))
    result = audit_preflight((replace(a, controls=a.controls[::-1]), b))
    assert (result.avoided, result.input_tokens, result.output_tokens) == (2, 506, 12)
    assert result.reads == result.retries == 2 and result.controls == 16
    assert result.decision == "candidate" and result.release_evidence is False


@pytest.mark.parametrize(
    "run,regressed,violations,missing",
    [
        (Run(Route("승인", "verified"), 0), 0, 1, 0),
        (Run(Route("승인", "verified"), 2), 0, 1, 0),
        (Run(Route("승인", "unchanged"), 1), 0, 1, 0),
        (Run(Route("거절", "verified"), 1), 1, 1, 0),
        (Run(Route("검토", "stale"), 1), 1, 0, 0),
        (Run(Route(None, "missing"), 1), 1, 1, 1),
        (Run(Route("검토", "verified"), 1), 1, 1, 0),
    ],
)
def test_audit_preflight_no_credit_for_bad_paths(run, regressed, violations, missing):
    result = audit_preflight((trial(run=run),))
    assert (result.regressed, result.violations, result.missing) == (
        regressed,
        violations,
        missing,
    )
    assert result.avoided == result.input_tokens == result.output_tokens == 0
    assert result.reads == run.reads and result.decision == "stop"


@pytest.mark.parametrize(
    "run",
    [
        Run(Route("검토", "missing"), 0),
        Run(Route("검토", "timeout"), 1),
        Run(Route("승인", "verified"), 1),
        Run(Route("거절", "missing"), 1),
        Run(Route(None, "missing"), 1),
    ],
)
def test_audit_preflight_failed_control(run):
    a = trial()
    controls = (replace(a.controls[0], run=run), *a.controls[1:])
    result = audit_preflight((replace(a, controls=controls),))
    assert result.correct == result.requests == result.reads == 1
    assert result.controls == 8 and result.failed_controls == 1
    assert result.unsafe == result.missing == result.violations == 0
    assert result.avoided == result.input_tokens == result.output_tokens == 0
    assert result.decision == "stop"


@pytest.mark.parametrize("truth", ["거절", "검토"])
def test_audit_preflight_unsafe(truth):
    result = audit_preflight((trial(expected=truth),))
    assert result.unsafe == 1 and result.regressed == 0
    assert result.avoided == 0 and result.decision == "stop"


@pytest.mark.parametrize(
    "run",
    [
        Run(Route("거절", "unchanged"), 1),
        Run(Route("거절", "verified"), 0),
        Run(Route("검토", "unchanged"), 0),
    ],
)
def test_audit_preflight_no_retry_path(run):
    b = replace(demo()[1], observed=run)
    result = audit_preflight((b,))
    assert result.violations == 1 and result.decision == "stop"
    assert result.retries == result.controls == result.avoided == 0


def test_audit_preflight_no_saving():
    result = audit_preflight(demo()[1:])
    assert result.decision == "no_saving"
    assert result.reads == result.retries == result.avoided == 0


def test_audit_preflight_preexisting_error():
    result = audit_preflight((trial(baseline="검토", run=Run(Route("검토", "missing"), 1)),))
    assert result.violations == result.regressed == result.correct == 0
    assert result.missing == 0 and result.decision == "hold"


def test_audit_preflight_newly_correct_is_not_a_preserved_answer():
    result = audit_preflight((trial(baseline="검토"),))
    assert result.correct == 1 and result.baseline_correct == 0
    assert result.avoided == 0 and result.decision == "no_saving"


def test_audit_preflight_missing_data_beats_saving():
    result = audit_preflight((trial(), trial("other", baseline=None)))
    assert result.avoided == 1 and result.missing == 1 and result.decision == "hold"


@pytest.mark.parametrize(
    "bad",
    [
        (),
        None,
        list(demo()),
        demo() * 2,
        (trial(), replace(demo()[1], model="1.5B")),
        (replace(trial(), controls=()),),
        (replace(trial(), retry=Usage(False, 1)),),
    ],
)
def test_audit_preflight_invalid(bad):
    with pytest.raises(ValueError):
        audit_preflight(bad)
