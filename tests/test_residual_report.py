"""Cross-check learner diagnostics, order accounting and disclosure boundaries."""

import json
from dataclasses import replace
from itertools import product

import pytest

from rule_replay import store
from rule_replay.experiments import residual_report as report
from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.residual import audit_candidate, diagnose
from rule_replay.experiments.residual_inputs import Trial
from rule_replay.experiments.retry_inputs import Scored
from rule_replay.showcase import build

URL = "/v1/experiments/return-residual"
FACTS = WindowFacts(5, 7, "days", True, "confirmed")
DENIAL = Scored("Mock", "v7", FACTS, "거절", True, "거절", "검토", "승인")
LABELS = ("승인", "거절", "검토")


def test_each_reply_label_and_proposal():
    # Explicitly include correct deferrals and unsafe approvals inside the edit scope.
    clean = replace(DENIAL, version="v8", original="승인", called=False, reply=None, shadow="승인")
    retry_cases = {
        None: ("검토", "missing"),
        "승인": ("승인", "other_error"),
        "거절": ("검토", "repeat_denial"),
        "검토": ("검토", "retry_review"),
    }
    for reply, label, proposal in product(retry_cases, LABELS, (*LABELS, None)):
        old, reason = retry_cases[reply]
        row = replace(DENIAL, reply=reply, shadow=old, expected=label)
        if reply is not None:
            if old == label:
                reason = "correct"
            elif label != "승인":
                reason = "other_error"
        assert diagnose(row) == reason
        stats = audit_candidate((Trial(row, proposal), Trial(clean, "승인")))
        assert stats.repeated_cells == stats.repeated_orders == int(reason == "repeat_denial")
        assert (
            stats.recovered_cells
            == stats.repaired_orders
            == int(proposal == label and old != label)
        )
        assert stats.regressed == int(old == label and proposal != label)
        assert stats.unsafe == int(proposal == "승인" and label != "승인")
        assert stats.missing == int(reply is None or proposal is None)
        allowed = {old, None}
        if reply == "거절":
            allowed.add("승인")
        assert stats.off_scope == int(proposal not in allowed)
        assert stats.release_evidence is False


def test_simulated_scope_cannot_use_key():
    row = replace(DENIAL, version="v8", expected="검토")
    data = report.summarize((DENIAL, row))
    assert data == report.summarize((row, DENIAL))
    assert data.observed.repeated_cells == 1
    assert data.simulated.v8_only.regressed == 1
    assert data.simulated.both.recovered_cells == 1
    assert data.simulated.both.repaired_orders == 0
    for sim in (data.simulated.v8_only, data.simulated.both):
        assert sim.unsafe == 1 and sim.decision == "stop"


def test_api_and_public_files_agree(client):
    response = client.get(URL)
    assert response.status_code == 200
    payload = response.json()
    assert payload == json.loads(build.evidence(build.revision()))["return_residual"]
    assert set(payload) == {
        "dataset",
        "v7",
        "v8",
        "changed_orders",
        "changed_correct",
        "stable_correct",
        "observed",
        "simulated",
        "release_evidence",
    }
    assert payload["release_evidence"] is False
    assert payload["changed_correct"] == payload["changed_orders"] == 16
    assert payload["stable_correct"] == 30
    observed = payload["observed"]
    assert observed["repeated_cells"] == observed["remaining"] == 4
    assert observed["repeated_orders"] == 2
    assert observed["decision"] == "hold"
    assert payload["simulated"]["v8_only"]["repaired_orders"] == 0
    assert payload["simulated"]["both"]["repaired_orders"] == 2
    assert payload["simulated"]["both"]["decision"] == "retest"
    assert client.post(URL).status_code == 405


@pytest.mark.parametrize("target", ["observed", "v8_only", "both", "trace", "source"])
def test_modified_or_private_result_not_served(client, monkeypatch, target):
    read = store.data_file
    name = report.independent_retry.RECORD if target == "source" else report.RECORD
    data = json.loads(read(name))
    if target in ("source", "trace"):
        data["question"] = "private-text"
    elif target == "observed":
        data["observed"]["remaining"] = 0
    else:
        data["simulated"][target]["release_evidence"] = True
    monkeypatch.setattr(
        store, "data_file", lambda key: json.dumps(data) if key == name else read(key)
    )
    response = client.get(URL)
    assert response.status_code == 503 and "private-text" not in response.text
