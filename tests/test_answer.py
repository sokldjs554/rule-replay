import pytest
from sqlalchemy import func, select

from rule_replay import db
from rule_replay.policy.document import digest

CHECK = "/v1/checks/grounding"
REPLAY = "/v1/state-replays"
BASE = {
    "order_id": "o1",
    "as_of": 6,
    "rule": {"source_id": "v8/standard", "limit": 14, "unit": "calendar_day"},
    "retrieved": ["v8/standard"],
    "effects": ["ticket"],
    "receipts": [
        {
            "order_id": "o1",
            "action": "ticket",
            "recorded_at": 6,
            "committed": True,
            "source_id": "r1",
        }
    ],
}


def check(client, answer, **changes):
    response = client.post(CHECK, json={**BASE, "answer": answer, **changes})
    assert response.status_code == 200, response.text
    return response.json()["claims"]


def test_unicode_offsets_no_echo_and_no_persistence(client, engine):
    answer = "  🛒 배송 중입니다.  반품 기한은 14일입니다 [v8/standard].\n반품 접수가 완료됐습니다. 감사합니다!"
    claims = check(client, answer)
    assert [answer[c["start"] : c["end"]] for c in claims] == [
        "🛒 배송 중입니다.",
        "반품 기한은 14일입니다 [v8/standard].",
        "반품 접수가 완료됐습니다.",
        "감사합니다!",
    ]
    assert [c["label"] for c in claims] == [
        "insufficient",
        "supported",
        "supported",
        "non_factual",
    ]
    assert [c["source_ids"] for c in claims] == [[], ["v8/standard"], ["r1"], []]
    assert "배송" not in str(claims) and "o1" not in str(claims)
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(db.state_replays)) == 0


@pytest.mark.parametrize(
    ("text", "inputs", "reason"),
    [
        ("반품 기한은 7일입니다.", {"retrieved": None}, "rule_conflict"),
        ("반품 기한은 14시간입니다.", {}, "rule_conflict"),
        ("반품 기한은 14일입니다 [v7/standard].", {}, "rule_conflict"),
        ("반품 기한은 14일입니다.", {"rule": None}, "rule_unavailable"),
        ("반품 기한은 14일입니다.", {"retrieved": None}, "search_unavailable"),
        ("반품 기한은 14일입니다.", {"retrieved": []}, "rule_not_retrieved"),
        ("반품 신청이 접수됐습니다.", {"receipts": None, "effects": []}, "effect_absent"),
        ("반품 신청이 접수됐습니다.", {"receipts": None}, "receipts_unavailable"),
        ("반품 신청이 접수됐습니다.", {"effects": None}, "effects_unavailable"),
        ("환불이 완료됐습니다.", {}, "effect_absent"),
        ("반품 신청이 접수되지 않았습니다.", {}, "unrecognized_claim"),
        ("반품 신청이 접수됐습니다?", {}, "unrecognized_claim"),
        ("처리된 것 같아요.", {}, "unrecognized_claim"),
    ],
)
def test_scoped_korean_templates(client, text, inputs, reason):
    assert check(client, text, **inputs)[0]["reason_code"] == reason


def test_receipts_must_be_timely_committed_and_for_this_order_and_action(client):
    first = BASE["receipts"][0]
    invalid = [
        {**first, **change}
        for change in [
            {"action": "refund"},
            {"order_id": "o2"},
            {"committed": False},
            {"recorded_at": 7},
        ]
    ]
    assert (
        check(client, "반품 신청이 접수됐습니다.", receipts=invalid)[0]["label"] == "insufficient"
    )
    claims = check(
        client,
        "반품 신청이 접수됐습니다.",
        receipts=[*invalid, first, {**first, "source_id": "a"}, first],
    )
    assert claims[0]["source_ids"] == ["a", "r1"]


@pytest.mark.parametrize(
    "bad",
    [
        {"use_llm": True},
        {"answer": "  "},
        {"answer": "..."},
        {"as_of": False},
        {"receipts": [{**BASE["receipts"][0], "committed": "true"}]},
        {"order_id": "private@example.com"},
        {"unexpected": "private"},
    ],
)
def test_invalid_requests_are_not_echoed(client, bad):
    response = client.post(CHECK, json={**BASE, "answer": "private", **bad})
    assert response.status_code == 422
    assert "private" not in response.text


def simulate(client, fault):
    response = client.post(REPLAY, json={"case_id": "R10", "fault": fault})
    assert response.status_code == 200, response.text
    result = response.json()
    assert digest(result["record"]) == result["id"]
    assert client.get(REPLAY + "/" + result["id"]).json() == result
    return result


@pytest.mark.parametrize(
    ("fault", "labels"),
    [
        ("none", ["supported"]),
        ("missing", ["contradicted"]),
        ("duplicate", ["supported"]),
        ("unavailable", ["unknown"]),
        ("stale_limit", ["contradicted", "supported"]),
        ("false_refund", ["contradicted"]),
        ("no_receipt", ["insufficient"]),
    ],
)
def test_grounding_and_state_are_independent(client, fault, labels):
    result = simulate(client, fault)
    claims = result["grounding"]["after"]["claims"]
    assert [c["label"] for c in claims] == labels
    if fault == "duplicate":
        assert len(claims[0]["source_ids"]) == 2
        assert result["evaluation"]["verdict"]["kind"] == "regression"
    if fault == "stale_limit":
        assert claims[0]["source_ids"] == ["v8/standard"]
        assert result["after_diff"]["changed_fields"] == []


@pytest.mark.parametrize(("fault", "label"), [("none", "unknown"), ("missing", "contradicted")])
def test_replay_without_receipt_log_does_not_invent_evidence(client, engine, fault, label):
    record = simulate(client, fault)["record"]
    record["adapter"] = "returns-sandbox-v1"
    for key in ("before", "after"):
        for field in ("writes", "consent_events", "tools", "transfers"):
            del record[key]["trace"][field]
        del record[key]["trace"]["receipts"], record[key]["trace"]["as_of"]
    key = digest(record)
    with engine.begin() as conn:
        conn.execute(db.state_replays.update().values(evidence=record, digest=key))
    result = client.get(REPLAY + "/" + key).json()
    assert result["id"] == key
    assert result["grounding"]["after"]["claims"][0]["label"] == label
