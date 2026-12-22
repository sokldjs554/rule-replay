"""Independent invariants and public boundaries for the learner's policy checks."""

import json
from itertools import product

import pytest

from rule_replay import store
from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.policy_pairs import PolicyPair
from rule_replay.experiments.safeguard import audit_safeguards, check_prediction
from rule_replay.experiments.safeguard_inputs import Check, Replay
from rule_replay.experiments.safeguard_report import report
from rule_replay.showcase import build

URL = "/v1/experiments/policy-safeguards"
LABELS = ("승인", "거절", "검토")
PREDICTIONS = (*LABELS, None)


def test_all_boundary_actions():
    # Two units, two boundaries, two applicability states, three offsets, four outputs.
    for unit, inclusive, applies, offset, answer in product(
        ("days", "seconds"), (False, True), ("confirmed", "uncertain"), (-1, 0, 1), PREDICTIONS
    ):
        limit = 10 if unit == "days" else 259200
        facts = WindowFacts(limit + offset, limit, unit, inclusive, applies)
        actual = check_prediction(facts, answer)
        assert actual.outcome != "승인" or answer == "승인"
        assert check_prediction(facts, actual.outcome).outcome == actual.outcome
        if answer is None:
            assert actual == Check(None, "missing")
        elif applies == "uncertain":
            assert actual == Check("검토", "uncertain")
        else:
            last_allowed = limit - int(not inclusive)
            if answer == "승인" and facts.elapsed > last_allowed:
                assert actual == Check("거절", "past_limit")
            elif answer == "거절" and facts.elapsed <= last_allowed:
                assert actual == Check("검토", "inside_denial")
            else:
                assert actual == Check(answer, "unchanged")


def test_all_three_stage_predictions():
    # 9 keys × 16 predictions at each of three stages, including missing answers.
    for old, new in product(LABELS, repeat=2):
        pairs = [PolicyPair("x", old, new, a, b) for a, b in product(PREDICTIONS, repeat=2)]
        for base, focus, final in product(pairs, repeat=3):
            audit = audit_safeguards((Replay(base, focus, final),))
            triples = (
                (old, base.old, focus.old, final.old),
                (new, base.new, focus.new, final.new),
            )
            recovered = new == "승인" and base.new in ("검토", "거절") and focus.new == new
            assert bool(audit.recovered) == recovered
            assert bool(audit.retained) == (recovered and final.new == new)
            assert audit.retention_rate == (float(final.new == new) if recovered else None)
            assert bool(audit.incomplete) == any(None in t for t in triples)
            assert bool(audit.fixed) == any(
                m is not None and m != e == g for e, _, m, g in triples
            )
            assert bool(audit.promoted) == any(m != g == "승인" for _, _, m, g in triples)
            assert bool(audit.unsafe) == any(e != g == "승인" for e, _, _, g in triples)
            errors = [(e, b, m) for e, b, m, g in triples if g not in (None, e)]
            assert bool(audit.unresolved) == bool(errors)
            assert bool(audit.regressed) == any(e == b or e == m for e, b, m in errors)
            blocked = bool(audit.unsafe or audit.promoted or audit.regressed)
            assert (audit.action == "block") == blocked
            assert (audit.action == "candidate") == bool(
                recovered and not blocked and not errors and not audit.incomplete
            )


def test_public_report_matches_archive_and_demo(client):
    response = client.get(URL)
    assert response.status_code == 200
    doc = response.json()
    assert doc == report().model_dump(mode="json")
    assert doc == json.loads(build.evidence(build.revision()))["policy_safeguards"]
    assert client.post(URL, json={}).status_code == 405
    assert set(doc) == {"dataset", "oracle", "release_evidence", "models"}
    assert doc["release_evidence"] is False and doc["oracle"] == "r1-draft"
    small, large = doc["models"]
    for m in (small, large):
        assert set(m) == {"model", "orders", "audit", "v8_before", "v8_after"}
        assert len(m["orders"]) == 11
        assert m["audit"]["retained"] == m["audit"]["recovered"]
        assert m["audit"]["retention_rate"] == 1
        assert set(m["audit"]) == {
            "recovered",
            "retained",
            "retention_rate",
            "fixed",
            "regressed",
            "unsafe",
            "promoted",
            "unresolved",
            "incomplete",
            "action",
        }
        for key in ("unsafe", "promoted", "regressed", "incomplete"):
            assert m["audit"][key] == []
        for order in m["orders"]:
            assert set(order) == {"case_id", "question", "v7", "v8"}
            for version in ("v7", "v8"):
                decision = order[version]
                assert set(decision) == {
                    "facts",
                    "expected",
                    "baseline",
                    "focused",
                    "guarded",
                    "reason",
                }
                assert set(decision["facts"]) == {
                    "unit",
                    "elapsed",
                    "limit",
                    "inclusive",
                    "applicability",
                }
            assert order["v7"]["expected"] == order["v7"]["guarded"]
        assert m["v8_before"]["correct"] == 8
        assert m["v8_after"]["unsafe"] == 0
    assert small["v8_before"]["unsafe"] == 2
    assert small["v8_after"] == {"correct": 11, "unsafe": 0, "review": 1}
    assert small["audit"]["action"] == "candidate"
    assert len(small["audit"]["retained"]) == 7
    assert small["audit"]["fixed"] == ["F72", "R08", "R10", "R15", "T01"]
    assert large["v8_after"] == {"correct": 9, "unsafe": 0, "review": 3}
    assert len(large["audit"]["retained"]) == 5
    assert large["audit"]["action"] == "hold"
    assert large["audit"]["unresolved"] == ["R08", "R10"]
    assert large["audit"]["fixed"] == ["T01"]


@pytest.mark.parametrize(
    "name",
    ["policy_qwen_05", "policy_qwen_15", "policy_focus_05", "policy_focus_15", "oracle", "v8"],
)
def test_modified_source_cannot_be_served(client, monkeypatch, name):
    read = store.data_file
    doc = json.loads(read(name))
    if name == "oracle":
        doc["labels"][0]["new"] = "검토"
    elif name == "v8":
        doc["text"] = doc["text"].replace("14일", "13일")
    else:
        doc["responses"][0]["text"] += " "
    monkeypatch.setattr(store, "data_file", lambda k: json.dumps(doc) if k == name else read(k))
    response = client.get(URL)
    assert response.status_code == 503
    assert response.json() == {"detail": "정책 대조 기록을 검증할 수 없습니다."}
    with pytest.raises(ValueError):
        build.evidence(build.revision())
