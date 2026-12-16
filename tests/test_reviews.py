from concurrent.futures import ThreadPoolExecutor

import pytest

from rule_replay import db
from rule_replay.policy.document import digest
from rule_replay.reviews import rounds


def start(client):
    response = client.post("/v1/reviews")
    assert response.status_code == 201
    return response.json()


def url(sheet):
    return "/v1/reviews/" + sheet["id"]


def vote(client, sheet, seat, case="T01", **changes):
    body = {
        "target": sheet["target"],
        "note": "경과 조항을 확인해야 합니다.",
        "old": "거절",
        "new": "검토",
        "clause": "standard",
    }
    return client.post(url(sheet) + f"/seats/{seat}/{case}", json=body | changes)


def release(client, sheet=None):
    extra = {"review_id": sheet["id"]} if sheet else {}
    return client.post("/v1/releases", json={"case_id": "R10", **extra}).json()


def approve(client, drill):
    return client.post(
        "/v1/releases/" + drill["id"] + "/approve",
        json={
            "revision": drill["revision"],
            "bundle": drill["history"][0]["bundle"],
            "transition": "manual_review",
        },
    )


def test_round_hides_unpaired_votes_and_predictions(client):
    sheet = start(client)
    assert len(sheet["items"]) == 39 and sheet["scope"] == "sandbox-draft"
    assert len({i["case"]["family"] for i in sheet["items"]}) == 39
    empty = dict(paired=0, missing=39, observed=None, expected=None, kappa=None, disputes=[])
    assert sheet["stats"]["by_version"] == {"old": empty, "new": empty}
    assert not {"oracle", "labels", "trace", "predictions"} & sheet.keys()
    assert vote(client, sheet, "a").status_code == 201
    for role in ("b", "arbiter"):
        other = client.get(url(sheet) + "/seats/" + role)
        assert other.json()["items"][0]["votes"] == []
        assert "경과 조항" not in other.text
        assert other.json()["stats"]["by_version"] == sheet["stats"]["by_version"]
    assert vote(client, sheet, "a").status_code == 409
    assert vote(client, sheet, "arbiter").status_code == 409
    assert client.get(url(sheet) + "/snapshot").status_code == 409
    assert vote(client, sheet, "b").json()["stats"]["kappa"] is None
    assert vote(client, sheet, "arbiter").status_code == 409


def test_disagreement_and_adjudication_do_not_rewrite_raw_agreement(client):
    sheet = start(client)
    assert approve(client, release(client)).status_code == 409
    vote(client, sheet, "a")
    assert approve(client, release(client, sheet)).status_code == 409
    dispute = vote(client, sheet, "b", new="승인").json()
    assert dispute["items"][0]["stage"] == "conflict"
    assert dispute["stats"]["agreement"] == 0
    versions = dispute["stats"]["by_version"]
    assert versions == {
        "old": dict(paired=1, missing=38, observed=1, expected=1, kappa=None, disputes=[]),
        "new": dict(paired=1, missing=38, observed=0, expected=0, kappa=0, disputes=["T01"]),
    }
    blocked = release(client, sheet)
    assert approve(client, blocked).status_code == 409
    judged = vote(client, sheet, "arbiter").json()
    assert judged["items"][0]["stage"] == "resolved"
    assert judged["stats"]["agreement"] == 0
    assert judged["stats"]["by_version"] == versions
    assert judged["stats"]["ambiguous"] == 1
    assert vote(client, sheet, "arbiter").status_code == 409
    assert approve(client, blocked).status_code == 409
    fresh = release(client, sheet)
    assert approve(client, fresh).status_code == 200
    vote(client, sheet, "a", "R10", new="승인")
    changed = client.get("/v1/releases/" + fresh["id"]).json()
    assert changed["stale"] and "bundle" in changed["decision"]["reasons"]
    assert approve(client, release(client, sheet)).status_code == 409


def test_wrong_consensus_and_mismatched_sources(client):
    sheet = start(client)
    for seat in ("a", "b"):
        assert vote(client, sheet, seat, new="승인").status_code == 201
    assert approve(client, release(client, sheet)).status_code == 409
    assert vote(client, start(client), "a", target=sheet["target"]).status_code == 409


@pytest.mark.parametrize(
    "patch",
    [
        {"note": "private@example.org"},
        {"note": "010 1234 5678"},
        {"old": "pass"},
        {"seat": "a"},
        {"clause": "fresh"},
        {"at": 1},
    ],
)
def test_invalid_ballots_do_not_persist_or_echo(client, patch):
    sheet = start(client)
    result = client.post(
        url(sheet) + "/seats/a/T01",
        json={
            "target": sheet["target"],
            "note": "경과 규정 확인 요청",
            "old": "거절",
            "new": "검토",
            "clause": "standard",
            **patch,
        },
    )
    assert result.status_code == 422 and "private" not in result.text
    assert client.get(url(sheet) + "/seats/a").json()["items"][0]["stage"] == "open"


def test_concurrent_submissions_and_tamper_detection(client, engine):
    sheet = start(client)
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda _: vote(client, sheet, "a").status_code, range(2)))
    assert sorted(statuses) == [201, 409]
    with engine.begin() as conn:
        conn.execute(db.review_votes.update().values(body={"note": "private"}))
    result = client.get(url(sheet) + "/seats/a")
    assert result.status_code == 503 and "private" not in result.text


def test_full_draft_export_is_separate_from_oracle(client, engine):
    sheet = start(client)
    before = client.get("/v1/workspace").json()["oracle"]
    # Synthetic votes exercise export and agreement statistics only.
    with engine.begin() as conn:
        for i, row in enumerate(sheet["items"]):
            case = row["case"]
            body = rounds.Submission(
                target=sheet["target"],
                old="거절",
                new="승인" if i % 2 else "검토",
                clause=case["references"][0],
                note="합성 검토용 테스트 입력",
            )
            for seat in ("a", "b"):
                rounds.submit(conn, sheet["id"], seat, case["id"], body)
    exported = client.get(url(sheet) + "/snapshot").json()
    assert exported == client.get(url(sheet) + "/snapshot").json()
    assert exported["digest"] == digest(exported["snapshot"])
    assert exported["snapshot"]["stats"]["kappa"] == 1
    versions = exported["snapshot"]["stats"]["by_version"]
    assert versions["old"]["paired"] == 39 and versions["old"]["kappa"] is None
    assert versions["new"]["missing"] == 0 and versions["new"]["kappa"] == 1
    assert versions == client.get(url(sheet) + "/seats/a").json()["stats"]["by_version"]
    assert exported["snapshot"]["status"] == "sandbox-draft"
    assert len(exported["snapshot"]["labels"]) == 39
    assert before == client.get("/v1/workspace").json()["oracle"]


def test_live_sandbox_stops_using_candidate_after_review_evidence_changes(client):
    sheet = start(client)
    for seat in ("a", "b"):
        vote(client, sheet, seat)
    drill = approve(client, release(client, sheet)).json()
    path = "/v1/releases/" + drill["id"]
    target = {"revision": drill["revision"], "bundle": drill["history"][0]["bundle"]}
    active = client.post(path + "/canary", json=target).json()
    assert active["candidate_percent"] == 5
    # Additional development inputs are outside the release set.
    vote(client, sheet, "a", "D01")
    assert client.get(path).json()["candidate_percent"] == 5
    vote(client, sheet, "a", "R10", new="승인")
    assert client.get(path).json()["candidate_percent"] == 0
    assert (
        client.post(path + "/probe", json={"conversation": "demo-5", "case_id": "R10"}).json()[
            "version"
        ]
        == "v7"
    )
    restore = client.post(
        path + "/rollback",
        json={**target, "revision": active["revision"], "reason": "manual", "restore": "v7"},
    )
    assert restore.status_code == 200


def test_changed_review_source_allows_read_only(client, monkeypatch):
    sheet = start(client)
    for seat in ("a", "b"):
        vote(client, sheet, seat)
    original = rounds.packet

    def altered(ws):
        return original(ws).model_copy(update={"oracle_revision": "r2"})

    monkeypatch.setattr(rounds, "packet", altered)
    assert not client.get(url(sheet) + "/seats/a").json()["current"]
    assert vote(client, sheet, "a", "R10").status_code == 409
    assert approve(client, release(client, sheet)).status_code == 409
