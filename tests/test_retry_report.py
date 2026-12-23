"""Check both submitted algorithms against independent routing and audit expectations."""

import json
from itertools import product

import pytest

from rule_replay import store
from rule_replay.experiments import deadline_report, retry_report
from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.retry_inputs import Counts, Scored
from rule_replay.experiments.retry_policy import audit_retries, reconsider
from rule_replay.showcase import build

URL = "/v1/experiments/return-retry"
LABELS = ("승인", "검토", "거절")
OPTIONS = (*LABELS, None)
FACTS = WindowFacts(2, 7, "days", True, "confirmed")
STABLE = Scored("Synthetic", "v8", FACTS, "승인", False, None, "승인", "승인")


def test_all_route_and_trace_combinations():
    for unit, inclusive, app, elapsed, raw in product(
        ("days", "seconds"), (True, False), ("confirmed", "uncertain"), (6, 7, 8), OPTIONS
    ):
        facts = WindowFacts(elapsed, 7, unit, inclusive, app)
        inside = elapsed < 7 or elapsed == 7 and inclusive
        needed = app == "confirmed" and inside and raw == "거절"
        base = raw
        if raw is not None:
            if app == "uncertain" or needed:
                base = "검토"
            elif not inside and raw == "승인":
                base = "거절"
        for answer in OPTIONS:
            calls = []

            def ask(value=answer, trace=calls):
                trace.append(value)
                return value

            assert reconsider(facts, raw, ask) == ("승인" if needed and answer == "승인" else base)
            assert calls == ([answer] if needed else [])
        for (called, reply), result, key in product(
            [(False, None), *((True, v) for v in OPTIONS)], OPTIONS, LABELS
        ):
            row = Scored("Synthetic", "v7", facts, raw, called, reply, result, key)
            report = audit_retries((row, STABLE))
            target = "승인" if needed and reply == "승인" else base
            before, after = base == key, result == key
            missing = raw is None or result is None or (called and reply is None)
            violation = called != needed or result != target
            unsafe = result == "승인" and key != "승인"
            gain, loss = not before and after, before and not after
            assert report.v7 == Counts(
                1,
                int(before),
                int(after),
                int(called),
                int(missing),
                int(gain),
                int(loss),
                int(unsafe),
                int(violation),
            )
            assert report.retried_orders == int(called)
            assert report.fully_recovered_orders == int(gain)
            expected = "retest" if gain and not missing else "hold"
            assert report.decision == ("stop" if violation or unsafe or loss else expected)
            assert report.release_evidence is False


def test_public_replay_agrees_with_previous_comparison(client):
    resp = client.get(URL)
    assert resp.status_code == 200
    doc = resp.json()
    assert doc == json.loads(build.evidence(build.revision()))["return_retry"]
    assert set(doc) == {
        "dataset",
        "results",
        "v7",
        "v8",
        "original_input",
        "original_output",
        "release_evidence",
    }
    assert doc["original_input"] == 20076 and doc["original_output"] == 576
    result = doc["results"]
    assert result["release_evidence"] is doc["release_evidence"] is False
    assert result["decision"] == "retest"
    assert result["fully_recovered_orders"] == result["retried_orders"] == 2
    prev = deadline_report.report()
    for version, attempts, inp in (("v7", 2, 426), ("v8", 1, 215)):
        counts = result[version]
        old = getattr(prev, version)
        assert counts["n"] == counts["after_correct"] == 48
        assert counts["before_correct"] == old.original.guarded_correct
        assert counts["attempts"] == counts["recovered"] == attempts
        assert not any(counts[k] for k in ("missing", "regressed", "unsafe", "violations"))
        assert doc[version] == dict(
            blanket_correct=old.assisted.guarded_correct,
            skipped_regressions=old.approval_to_review,
            skipped_new_unsafe=1,
            extra_input=inp,
            extra_output=6 * attempts,
        )
    assert client.post(URL).status_code == 405


@pytest.mark.parametrize("fault", ["authority", "verdict", "usage", "trace", "result"])
def test_reject_corrupted_aggregate(client, monkeypatch, fault):
    read = store.data_file
    doc = json.loads(read(retry_report.RECORD))
    if fault == "authority":
        doc["results"]["release_evidence"] = True
    elif fault == "verdict":
        doc["results"]["decision"] = "hold"
    elif fault == "usage":
        doc["v8"]["extra_input"] += 1
    elif fault == "trace":
        doc["results"]["v7"]["order_id"] = "private"
    else:
        doc["results"]["v8"]["violations"] = 1
    monkeypatch.setattr(
        store,
        "data_file",
        lambda key: json.dumps(doc) if key == retry_report.RECORD else read(key),
    )
    response = client.get(URL)
    assert response.status_code == 503 and "private" not in response.text
    with pytest.raises(ValueError):
        build.evidence(build.revision())
