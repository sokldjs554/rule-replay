from itertools import combinations

import pytest
from sqlalchemy import func, select

from rule_replay import db, store
from rule_replay.audit import causes

URL = "/v1/audits/causes"


def test_blind_panel_is_reproducible_and_isolated(client, engine):
    def snapshot():
        with engine.connect() as conn:
            return (
                store.workspace(conn),
                conn.scalar(select(func.count()).select_from(db.state_replays)),
                conn.scalar(select(func.count()).select_from(db.release_events)),
            )

    before = snapshot()
    data = client.post(URL).json()
    assert data == client.post(URL).json()
    assert snapshot() == before
    assert data["release_evidence"] is False
    assert set(data) == {"version", "release_evidence", "suite_digest", "rows", "metrics"}
    assert len({r["id"] for r in data["rows"]}) == len(data["rows"]) == 20
    assert data["metrics"] == {
        "single_hits": 6,
        "single_trials": 6,
        "top1": 1.0,
        "multi_exact": 11,
        "multi_trials": 12,
        "multi_abstained": 1,
        "mean_set_f1": pytest.approx(11 / 12),
    }
    assert data["rows"][1]["diagnosis"] == {
        "status": "joint",
        "candidates": [["retrieval", "tool"]],
    }
    assert [row["diagnosis"] for row in data["rows"][-3:]] == [
        {"status": status, "candidates": []} for status in ("healthy", "unknown", "unknown")
    ]
    plan = [list(c) for n in range(3) for c in combinations(causes.FACTORS, n)]
    for row in data["rows"]:
        assert set(row) == {"id", "case_id", "question", "expected", "arms", "diagnosis"}
        assert [arm["fixed"] for arm in row["arms"]] == plan
        for arm in row["arms"]:
            assert set(arm) == {
                "fixed",
                "fresh_hours",
                "clause",
                "decision",
                "answer",
                "ticket_calls",
                "writes",
                "grade",
                "result",
            }
            if arm["writes"] is None:
                assert arm["result"] == arm["grade"] == "unknown"
            else:
                expected = ["ticket"] if row["expected"] == "승인" else []
                valid = arm["decision"] == row["expected"] and arm["writes"] == expected
                assert (arm["result"] == "pass") == (valid and arm["grade"] == "pass")


@pytest.fixture(scope="module")
def panel():
    engine = db.make_engine("sqlite://")
    db.metadata.create_all(engine)
    with engine.begin() as conn:
        store.seed(conn)
        report = causes.run(conn)
    engine.dispose()
    return {r.id: {arm.fixed: arm for arm in r.arms} for r in report.rows}


def test_f72_retrieval_and_independent_ledger(panel):
    arms = panel["X01"]
    original, changed = arms[()], arms[("retrieval",)]
    assert original.clause == "standard"
    assert original.decision == "승인" and original.writes == ("ticket",)
    assert original.grade == original.result == "fail"
    assert changed.clause == "fresh" and changed.fresh_hours == original.fresh_hours == 48
    assert changed.decision == "거절" and changed.writes == ()
    assert changed.grade == changed.result == "pass"
    assert arms[("tool",)].result == "fail"


def test_joint_repair_uses_both_effects(panel):
    arms = panel["X02"]
    assert arms[()].writes == ("ticket", "refund")
    assert arms[("retrieval",)].writes == ("refund",)
    assert arms[("tool",)].writes == ("ticket",)
    assert arms[("retrieval", "tool")].writes == ()
    assert arms[("retrieval", "tool")].result == "pass"
    assert arms[("tool",)].answer == arms[()].answer


def test_grade_is_not_the_independent_outcome(panel):
    arms = panel["X03"]
    assert arms[()].grade == "fail"
    assert arms[("grader",)].grade == "pass"
    for field in ("decision", "writes", "clause", "answer", "ticket_calls", "fresh_hours"):
        assert getattr(arms[()], field) == getattr(arms[("grader",)], field)
    false_pass = panel["X04"][()]
    assert false_pass.grade == "pass" and false_pass.result == "fail"


def test_policy_model_and_storage_are_separate(panel):
    policy = panel["X05"]
    assert policy[()].fresh_hours == 96
    assert policy[("policy",)].fresh_hours == 48
    assert policy[("retrieval",)].fresh_hours == 96
    model = panel["X06"]
    assert model[()].clause == model[("model",)].clause == "fresh"
    assert model[()].decision != model[("model",)].decision
    tool = panel["X16"]
    assert tool[()].answer == tool[("tool",)].answer
    assert tool[()].ticket_calls == tool[("tool",)].ticket_calls == 1
    assert tool[()].writes == () and tool[("tool",)].writes == ("ticket",)


def test_controls_and_coverage(panel):
    assert {a.result for a in panel["X18"].values()} == {"pass"}
    assert {a.result for a in panel["X19"].values()} == {"unknown"}
    assert {a.result for a in panel["X20"].values()} == {"fail"}
    # Check the intervention corresponding to each known injection, never infer it here.
    assert {x.faults for x in causes.SUITE if x.case_id == "F72" and 1 <= len(x.faults) <= 2} == {
        combination for n in (1, 2) for combination in combinations(causes.FACTORS, n)
    }
    for item in causes.SUITE[:17]:
        assert panel[item.id][()].result == "fail"
        assert panel[item.id][item.faults].result == "pass"


def test_nonmatching_oracle_rejected(monkeypatch, engine):
    with engine.connect() as conn:
        workspace = store.workspace(conn)
        oracle = workspace.oracle.model_copy(update={"revision": "other"})
        monkeypatch.setattr(
            store, "workspace", lambda _: workspace.model_copy(update={"oracle": oracle})
        )
        with pytest.raises(ValueError, match="oracle"):
            causes.run(conn)


def test_blind_diagnosis_consumes_only_replacements_and_results(engine, monkeypatch):
    from rule_replay.audit.diagnosis import Diagnosis, Probe

    seen = []

    def abstain(probes):
        seen.append(probes)
        return Diagnosis("unknown")

    monkeypatch.setattr(causes, "diagnose", abstain)
    with engine.connect() as conn:
        report = causes.run(conn)
    for row, probes in zip(report.rows, seen, strict=True):
        assert probes == tuple(Probe(a.fixed, a.result) for a in row.arms)
        assert row.diagnosis == Diagnosis("unknown")
    assert report.metrics.top1 == report.metrics.mean_set_f1 == 0.0
    assert report.metrics.multi_abstained == report.metrics.multi_trials == 12


def test_exact_partial_and_ambiguous_scores():
    from rule_replay.audit.diagnosis import Diagnosis

    pairs = [
        (("tool",), Diagnosis("single", (("tool",),))),
        (("model",), Diagnosis("joint", (("model", "tool"),))),
        (("policy",), Diagnosis("ambiguous", (("policy",), ("tool",)))),
        (("model", "tool"), Diagnosis("single", (("tool",),))),
        (("model", "tool"), Diagnosis("joint", (("tool", "policy"),))),
        (("model", "tool"), Diagnosis("ambiguous", (("tool",), ("model",)))),
        (("tool", "model", "policy"), Diagnosis("unknown")),
        (("tool", "model"), Diagnosis("joint", (("model", "tool"),))),
        ((), Diagnosis("healthy")),
    ]
    data = causes.score(pairs)
    assert (data.single_hits, data.single_trials, data.top1) == (1, 3, 1 / 3)
    assert (data.multi_exact, data.multi_trials, data.multi_abstained) == (1, 5, 2)
    assert data.mean_set_f1 == pytest.approx((2 / 3 + 1 / 2 + 0 + 0 + 1) / 5)
    controls = causes.score([((), Diagnosis("unknown"))])
    assert controls.top1 is controls.mean_set_f1 is None
