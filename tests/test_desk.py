import json
from pathlib import Path
from urllib.error import HTTPError

import pytest

from rule_replay import store
from rule_replay.adapters import desk
from rule_replay.registry.storage import get


def records():
    return json.loads(store.data_file("whys_evidence"))["records"]


@pytest.fixture
def sdk(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "sdk/src"))
    import rule_replay_sdk.desk as module

    return module


def check(engine, raw):
    with engine.begin() as conn:
        key = desk.submit(conn, desk.Evidence.model_validate(raw), "test")
        return desk.evaluate(get(conn, "trace", key))


@pytest.mark.parametrize(
    ("field", "value", "issue"),
    [
        ("adjacent", False, "attribution"),
        ("source_hash", None, "source"),
        ("text_hash", "0" * 64, "document"),
        ("service", "mysql", "document"),
    ],
)
def test_bad_citation(engine, field, value, issue):
    raw = records()[0]
    raw["citations"][0][field] = value
    assert issue in check(engine, raw)["issues"]


def test_missing_incident(engine):
    raw = next(r for r in records() if any(i.startswith("log:") for i in r["inline"]))
    raw["citations"] = [c for c in raw["citations"] if not c["ref"].startswith("log:")]
    assert {"inline", "incident"} <= set(check(engine, raw)["issues"])


def test_unverified_is_not_abstention(engine, sdk):
    case = desk.cases()[-1]
    record = {
        "id": "redact-me",
        "question": case["question"],
        "answer": "secret",
        "status": "withheld",
        "engine": "langgraph+mcp-stdio/offline",
        "model_calls": 0,
        "reason": "out_of_scope",
        "steps": [{"status": "failed"}],
    }
    compact = sdk.compact(case, record)
    assert "secret" not in str(compact) and "redact-me" not in str(compact)
    assert check(engine, compact)["verdict"]["kind"] == "unverified"


def test_reject_unknown_data(client):
    url = "/v1/integrations/five-whys"
    assert client.get(url + "/cases").json() == desk.cases()
    for extra in ({"question_hash": "f" * 64}, {"raw": "secret"}):
        response = client.post(
            url + "/traces", json=records()[0] | extra, headers={"Idempotency-Key": "t"}
        )
        assert response.status_code == 422 and "secret" not in response.text


def test_queue_rejection_and_pending_result(monkeypatch, sdk):
    agent = sdk.Desk()
    calls = []
    items = iter(
        [
            429,
            {"id": "test"},
            {"status": "done"},
            409,
            {"status": "done"},
            {"id": "test", "question": "q"},
        ]
    )

    def request(path, timeout, body=None):
        calls.append(path)
        item = next(items)
        if isinstance(item, int):
            raise HTTPError("", item, "", {"Retry-After": "0"}, None)
        if body:
            assert body == {"engine": "rules", "question": "q"}
        return item

    monkeypatch.setattr(agent, "_request", request)
    assert agent.investigate("q")["id"] == "test"
    assert calls == ["", "", "/test", "/test/result", "/test", "/test/result"]


def test_never_replay_unknown_post(monkeypatch, sdk):
    agent = sdk.Desk()
    attempts = []

    def request(*args):
        attempts.append(args)
        raise TimeoutError

    monkeypatch.setattr(agent, "_request", request)
    with pytest.raises(TimeoutError):
        agent.investigate("q")
    assert len(attempts) == 1


def test_incorrect_log_from_right_service(engine):
    raw = next(r for r in records() if "log:1690" in r["inline"])
    raw["inline"].remove("log:1690")
    raw["inline"].append("log:1")
    next(c for c in raw["citations"] if c["ref"] == "log:1690")["ref"] = "log:1"
    assert check(engine, raw)["issues"] == ["incident"]


def test_blind_review_splits_draft_disputes():
    from rule_replay.adapters.desk_review import compare, sheet

    a, b = sheet("A"), sheet("B")
    assert all(v is None for v in a["labels"].values())
    with pytest.raises(ValueError):
        compare(a, b)
    for review in (a, b):
        review["labels"] = desk.contract()[1]["labels"]
        review["labels"]["W25"]["reason"] = "insufficient_evidence"
    b["labels"]["W01"]["documents"].reverse()
    a["labels"]["W24"]["reason"] = "insufficient_evidence"
    report = compare(a, b)
    assert report["agree"] == 24 and report["disagreements"] == ["W24"]
    assert report["draft_conflicts"] == ["W25"] and report["status"] == "draft"
    with pytest.raises(ValueError):
        compare(a, a)
    b["questions"][0]["question"] = "changed"
    with pytest.raises(ValueError):
        compare(a, b)
