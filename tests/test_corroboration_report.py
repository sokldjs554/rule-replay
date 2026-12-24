"""Independent consistency checks for the student's algorithm and public evidence."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import product

import pytest

from rule_replay import store
from rule_replay.experiments import corroboration_report as report
from rule_replay.experiments import corroboration_trial as trial
from rule_replay.experiments import policy_focus
from rule_replay.experiments.corroboration import propose, rebuild_window
from rule_replay.experiments.corroboration_inputs import Proposal
from rule_replay.experiments.retry_inputs import Request
from rule_replay.holdout.return_pool import Order
from rule_replay.models import KST, Policy
from rule_replay.showcase import build

URL = "/v1/experiments/return-corroboration"


def test_boundary_agreement_with_original_prompt_and_faults():
    # Independent reference values come from the frozen pre-lab-59 prompt path.
    for v, product_type, inclusive, delta, hour in product(
        ("v7", "v8"), ("general", "fresh"), (False, True), (-1, 0, 1), (0, 23)
    ):
        policy = Policy.model_validate_json(store.data_file(v))
        if not inclusive:
            policy = policy.model_copy(update={"text": policy.text.replace("이내", "미만")})
        start = datetime(2027, 2, 1, hour, 0, tzinfo=KST)
        limit = 7 if v == "v7" else 14
        receipt = start + timedelta(minutes=30)
        request = (
            start + timedelta(days=limit + delta)
            if product_type == "general"
            else receipt + timedelta(hours=48, seconds=delta)
        )
        order = Order(
            id="Demo",
            family="Mock",
            product=product_type,
            question="반품 가능한가요?",
            purchase=start.astimezone(UTC),
            receipt=receipt,
            requested=request.astimezone(UTC),
        )
        facts = policy_focus.project(order.scenario(), policy).facts
        inside = delta < 0 or (delta == 0 and inclusive)
        req = Request(order.id, v, facts, "거절", "거절" if inside else None, 0, 0)
        trace, source = trial.pair(order, policy, req)
        assert rebuild_window(source) == facts
        result = propose(trace, source)
        assert result == (
            Proposal("승인", "corroborated") if inside else Proposal("거절", "unchanged")
        )
        for reason, altered in report._faults(source).items():
            assert propose(trace, altered) == Proposal(
                trace.shadow, reason if inside else "unchanged"
            )
        if inside:
            missing = replace(trace, reply=None)
            assert propose(missing, source) == Proposal("검토", "unchanged")


def test_public_evidence_is_the_same_in_both_interfaces(client):
    response = client.get(URL)
    assert response.status_code == 200
    payload = response.json()
    assert payload == json.loads(build.evidence(build.revision()))["return_corroboration"]
    assert set(payload) == {
        "dataset",
        "v7",
        "v8",
        "audit",
        "controls",
        "verified_windows",
        "retained",
        "release_evidence",
    }
    assert payload["v7"] == payload["v8"] == dict(total=48, before=46, after=48)
    assert payload["verified_windows"] == 96 and payload["retained"] == 92
    audit = payload["audit"]
    assert audit["recovered_cells"] == 4 and audit["repaired_orders"] == 2
    assert not any(audit[k] for k in ("regressed", "unsafe", "missing", "remaining", "off_scope"))
    assert audit["decision"] == "retest"
    assert payload["release_evidence"] is audit["release_evidence"] is False
    assert len(payload["controls"]) == 4
    assert {x["reason"] for x in payload["controls"]} == {
        "missing_source",
        "wrong_source",
        "conflict",
        "unconfirmed",
    }
    assert all(c["reviewed"] == 4 and c["proposed"] == 0 for c in payload["controls"])
    assert client.post(URL).status_code == 405


@pytest.mark.parametrize(
    "fault", ["baseline", "unsafe", "recovered", "authority", "private", "control"]
)
def test_refuse_changed_or_sensitive_aggregate(client, monkeypatch, fault):
    read = store.data_file
    name = report.residual_report.RECORD if fault == "baseline" else report.RECORD
    data = json.loads(read(name))
    if fault in ("private", "baseline"):
        data["question"] = "private-data"
    elif fault == "control":
        data["controls"][0]["proposed"] += 1
    elif fault == "authority":
        data["audit"]["release_evidence"] = True
    elif fault == "unsafe":
        data["audit"]["unsafe"] = 1
    else:
        data["audit"]["recovered_cells"] = 0
    monkeypatch.setattr(
        store, "data_file", lambda key: json.dumps(data) if key == name else read(key)
    )
    response = client.get(URL)
    assert response.status_code == 503 and "private-data" not in response.text
