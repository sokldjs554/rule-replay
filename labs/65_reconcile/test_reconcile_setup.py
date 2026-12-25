"""Exercise both transports without running a learner algorithm."""

import os
import re
from collections import Counter
from dataclasses import replace

import pytest
from reconcile_demo import exercise_transport

from rule_replay.experiments import preflight_report, reconcile_pg, reconcile_report
from rule_replay.experiments.reconcile_inputs import (
    Decision,
    validate_decision_input,
    validate_recovery_input,
)
from rule_replay.experiments.reconcile_trial import (
    CASES,
    Script,
    example,
    execute,
    replay,
    requests,
    snapshot,
)
from rule_replay.experiments.reservation_inputs import State


@pytest.mark.parametrize(("model", "n"), [("0.5B", 1), ("1.5B", 10)])
def test_frozen_schedule_and_effects(model, n):
    batch = requests(model)
    assert len(batch) == len({row.binding for row in batch}) == n
    assert all(row.route.reason == "verified" for row in batch)
    expected = {"cases": 14 * n, "locked": n, "writes": 3 * n}
    assert exercise_transport(Script(), batch) == expected
    # Use only the existing disposable PostgreSQL service in the GitHub Actions job.
    url = os.getenv("DATABASE_URL", "")
    if os.getenv("GITHUB_ACTIONS") == "true" and url.startswith("postgresql"):
        match = re.fullmatch(r"postgresql\+psycopg://ci@127\.0\.0\.1:(\d+)/replay_test", url)
        assert match, "Expected the dedicated local CI service"
        with reconcile_pg.sandbox(int(match[1])) as pg:
            assert pg.first.info.server_version // 10000 == 17
            assert len({c.info.backend_pid for c in (pg.first, pg.actor, pg.observer)}) == 3
            assert exercise_transport(pg, batch) == expected
            observed = reconcile_report.measure(model, batch, pg)
            assert observed == reconcile_report.measure(model, batch, Script())


def test_changed_preflight_source(monkeypatch):
    monkeypatch.setattr(preflight_report, "FINGERPRINT", "invalid")
    with pytest.raises(ValueError):
        requests("0.5B")


def test_fixture_counts_and_no_unbounded_recovery():
    assert len(CASES) == len({case.name for case in CASES}) == 14
    assert Counter(c.expected.action for c in CASES) == {"confirm": 4, "review": 10}
    assert sum(c.calls.count("retry") for c in CASES) == 6
    assert sum(c.calls.count("probe") for c in CASES) == 19
    assert all(c.calls in ((), ("probe",), ("probe", "retry", "probe")) for c in CASES)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_transport_expected_states(case):
    item = example()
    transport = Script()
    transport.start(item, case)
    if case.start == "pending":
        with pytest.raises(BlockingIOError):
            transport.probe()
    else:
        assert transport.probe() == snapshot(item, case.start)
    if "retry" in case.calls:
        if case.effect.startswith("lost-"):
            with pytest.raises(TimeoutError):
                transport.retry()
        else:
            assert transport.retry() is None
    assert transport.finish() == (snapshot(item, case.final), case.writes)


def test_correct_answer_without_io_is_rejected():
    def guess(*args):
        return Decision("confirm", "matched")

    item = example()
    recorded = execute(item, CASES[0], Script(), guess)
    assert recorded.errors == ("calls",)
    assert execute(item, CASES[1], Script(), guess).errors == ("calls", "state", "writes")


@pytest.mark.parametrize("ops", ["r", "ppp", "prr"])
def test_execution_limits(ops):
    def exceed(item, probe, retry):
        for op in ops:
            (probe if op == "p" else retry)()

    with pytest.raises(ValueError):
        execute(example(), CASES[1], Script(), exceed)


def test_transport_finishes_when_callback_fails():
    class Watch(Script):
        closed = False

        def finish(self):
            self.closed = True
            return super().finish()

    watch = Watch()

    def fail(*args):
        raise RuntimeError("probe")

    with pytest.raises(RuntimeError):
        execute(example(), CASES[0], watch, fail)
    assert watch.closed


@pytest.mark.parametrize("batch", [(), (example(), example())])
def test_invalid_batch(batch):
    with pytest.raises(ValueError):
        replay(batch, Script(), lambda *args: pytest.fail("unexpected call"))


@pytest.mark.parametrize("bad", [1, 0, "false", None])
def test_retry_flag_type(bad):
    with pytest.raises(ValueError):
        validate_decision_input(example(), None, retried=bad)


@pytest.mark.parametrize("bad", [State(0, None), State(True, None), State(1, "invalid"), {}])
def test_malformed_ledger(bad):
    with pytest.raises(ValueError):
        validate_decision_input(example(), bad, retried=False)


@pytest.mark.parametrize(
    "patch", [{"revision": 0}, {"key": "bad"}, {"binding": None}, {"route": None}]
)
def test_malformed_intent(patch):
    with pytest.raises(ValueError):
        validate_recovery_input(replace(example(), **patch), lambda: None, lambda: None)
