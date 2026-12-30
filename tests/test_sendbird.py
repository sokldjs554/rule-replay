"""Exercise real v3 paths against a recording transport without any account or secrets."""

import json
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from rule_replay.sendbird import platform
from rule_replay.sendbird.console import create_console

ORIGIN = "http://127.0.0.1:8766"
KEY = "private-test-session"


class API:
    def __init__(self):
        self.calls = []
        self.members = []
        self.messages = {}
        self.channel = {}
        self.invited = False

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if method == "POST" and path == "/users":
            self.members.append(
                {"user_id": body["user_id"], "state": "invited" if self.invited else "joined"}
            )
            assert body["issue_access_token"] is True
            return {
                "user_id": body["user_id"],
                "is_created": True,
                "access_token": "private-access-token",
            }
        if method == "POST" and path == "/group_channels":
            assert body["is_public"] is body["is_distinct"] is False
            assert body["user_ids"] == [m["user_id"] for m in self.members]
            self.channel = dict(
                channel_url=body["channel_url"],
                custom_type=body["custom_type"],
                is_public=False,
                is_ephemeral=False,
                is_super=False,
                member_count=2,
                members=self.members,
            )
            return deepcopy(self.channel)
        base = "/group_channels/" + self.channel["channel_url"]
        if method == "GET" and path == base + "?show_member=true":
            return deepcopy(self.channel)
        if method == "PUT" and path == base + "/accept":
            next(m for m in self.members if m["user_id"] == body["user_id"])["state"] = "joined"
            return {}
        if method == "POST" and path == base + "/messages":
            assert body["send_push"] is False
            assert body["message_type"] == "MESG"
            number = 100 + len(self.messages)
            self.messages[number] = dict(
                message_id=number,
                type="MESG",
                channel_url=self.channel["channel_url"],
                user={"user_id": body["user_id"], "nickname": "private-name"},
                data=body["data"],
                message=body["message"],
                custom_type=body["custom_type"],
                created_at=1000 + number,
            )
            return deepcopy(self.messages[number])
        if method == "GET" and path.startswith(base + "/messages/"):
            return deepcopy(self.messages[int(path.split("/")[-1])])
        raise AssertionError((method, path))


def client_for(call=None):
    return TestClient(
        create_console(call, KEY), base_url=ORIGIN, headers={"Origin": ORIGIN, "X-RR-Session": KEY}
    )


def run(c, fault="missing", rev=0):
    return c.post("/turn", json={"fault": fault, "revision": rev})


def test_real_protocol_roundtrip_uses_stored_chat_and_the_replay():
    fake = API()
    fake.invited = True
    with client_for(fake) as c:
        assert not fake.calls
        response = run(c)
        assert response.status_code == 200
        assert not any(
            x in response.text
            for x in ["private-name", "private-access-token", fake.channel["channel_url"]]
        )
        actual = response.json()
        assert actual["mode"] == "sendbird" and actual["release_evidence"] is False
        assert actual["turn"]["question"] == fake.messages[100]["message"]
        assert actual["turn"]["message_ids"] == ["100", "101"]
        assert actual["turn"]["answer"] == fake.messages[101]["message"]
        assert [f["user"]["user_id"] for f in fake.messages.values()] == [
            m["user_id"] for m in fake.members
        ]
        assert len([x for x in fake.calls if x[0] == "PUT"]) == 2
        assert [p.split("/")[-1] for m, p, b in fake.calls if "/messages" in p] == [
            "messages",
            "100",
            "messages",
            "101",
        ]
        assert run(c).status_code == 409
        assert len(fake.messages) == 2
        second = run(c, "none", 1).json()
        assert second["turn"]["answer"] == actual["turn"]["answer"]
        assert second["turn"]["tickets"] == 1 and actual["turn"]["tickets"] == 0
        assert len(fake.members) == 2 and len(fake.messages) == 4
        assert len({b["dedup_id"] for m, p, b in fake.calls if p.endswith("/messages")}) == 4


@pytest.mark.parametrize(
    ("fault", "tickets", "claim", "goal", "verdict", "gate"),
    [
        ("none", 1, "supported", "resolved", "intended_change", "hold"),
        ("missing", 0, "contradicted", "unresolved", "regression", "block"),
        ("unavailable", None, "unknown", "unknown", "review", "hold"),
        ("duplicate", 2, "supported", "resolved", "regression", "block"),
        ("refund", 1, "supported", "resolved", "forbidden_write", "block"),
    ],
)
def test_dry_run_without_credentials(monkeypatch, fault, tickets, claim, goal, verdict, gate):
    monkeypatch.setattr(
        platform.http.client, "HTTPSConnection", lambda *a, **kw: pytest.fail("network")
    )
    with client_for() as c:
        response = run(c, fault).json()
        assert response["mode"] == "offline"
        turn = response["turn"]
        assert (
            turn["tickets"],
            turn["completion"],
            turn["resolution"],
            turn["verdict"],
            turn["gate"],
        ) == (tickets, claim, goal, verdict, gate)


@pytest.mark.parametrize(
    ("path", "change"),
    [
        ("?show_member=true", {"is_public": True}),
        ("?show_member=true", {"member_count": 3}),
        ("?show_member=true", {"members": []}),
        ("?show_member=true", {"is_ephemeral": True}),
        ("/100", {"channel_url": "other"}),
        ("/100", {"user": {"user_id": "other"}}),
        ("/100", {"type": "FILE"}),
        ("/100", {"message": "sensitive-value"}),
        ("/101", {"message_id": 100}),
        ("/101", {"data": "other"}),
        ("/101", {"custom_type": ""}),
        ("/101", {"message": "sensitive-value"}),
    ],
)
def test_untrusted_readback_never_advances(path, change):
    fake = API()

    def alter(method, url, body=None):
        result = fake(method, url, body)
        if method == "GET" and url.endswith(path):
            result.update(change)
        return result

    with client_for(alter) as c:
        r = run(c)
        assert r.status_code == 502 and "sensitive-value" not in r.text
        assert len(fake.messages) == (0 if path.startswith("?") else 1 if path == "/100" else 2)
        assert run(c, rev=1).status_code == 409


def test_timeout_is_not_retried_or_reported_as_success():
    fake = API()

    def timeout(method, path, body=None):
        result = fake(method, path, body)
        if path.endswith("/messages"):
            raise TimeoutError("sensitive-value")
        return result

    with client_for(timeout) as c:
        assert run(c).status_code == 502
        assert run(c).status_code == 409
        assert len(fake.messages) == 1
        state = c.get("/state")
        assert state.json()["stopped"] and "sensitive-value" not in state.text


def test_console_requires_local_session_and_fixed_input():
    fake = API()
    with client_for(fake) as c:
        assert KEY not in c.get("/").text
        assert c.get("/state", headers={"X-RR-Session": "wrong"}).status_code == 403
        assert c.get("/state", headers={"Host": "public.invalid"}).status_code in (400, 403)
        assert (
            c.post("/turn", headers={"Origin": "https://other.invalid"}, json={}).status_code
            == 403
        )
        for data in [
            {"revision": 0, "fault": "other"},
            {"revision": False, "fault": "none"},
            {"revision": 0, "fault": "none", "message": "private-message"},
        ]:
            res = c.post("/turn", json=data)
            assert res.status_code == 422 and "private-message" not in res.text
        assert not fake.calls


@pytest.mark.parametrize("app_id", ["evil.example", "x/path", "zz:80", "", "a@b", "a\n"])
def test_no_alternate_api_origin(app_id):
    with pytest.raises(ValueError):
        platform.Platform(app_id, "test-token")


def test_http_request_headers_and_failures(monkeypatch):
    seen = []

    class Wire:
        status = 200

        def __init__(self, host, timeout):
            assert host == "api-app-123.sendbird.com"
            assert 0 < timeout <= 15

        def request(self, method, path, body, headers):
            seen.append((method, path, headers["Api-Token"], json.loads(body)))

        def getresponse(self):
            return self

        def read(self, n):
            return b'{"error":false,"value":"example"}'

        def close(self):
            pass

    monkeypatch.setattr(platform.http.client, "HTTPSConnection", Wire)
    call = platform.Platform("app-123", "test-token")
    assert call("POST", "/users", {"nickname": "agent"})["value"] == "example"
    assert seen == [("POST", "/v3/users", "test-token", {"nickname": "agent"})]
    for status in [302, 401, 429, 500]:
        Wire.status = status
        with pytest.raises(platform.DeliveryError) as error:
            call("POST", "/users", {})
        assert "example" not in str(error.value) and "test-token" not in str(error.value)
    assert len(seen) == 5


def test_limit_even_with_fresh_revisions(monkeypatch):
    from rule_replay.sendbird import console

    monkeypatch.setattr(console, "evaluate", lambda fault: {"answer": "example"})
    fake = API()
    with client_for(fake) as c:
        for i in range(console.LIMIT):
            assert run(c, rev=i).status_code == 200
        assert run(c, rev=console.LIMIT).status_code == 409
        assert len(fake.messages) == 2 * console.LIMIT


def test_live_requires_interactive_confirmation(monkeypatch):
    from io import StringIO

    from rule_replay.sendbird import __main__ as cli

    monkeypatch.setattr(cli.sys, "argv", ["sendbird", "--live"])
    stream = StringIO("TEST\n")
    monkeypatch.setattr(cli.sys, "stdin", stream)
    with pytest.raises(SystemExit):
        cli.main()
    assert stream.tell() == 0
    monkeypatch.setattr(stream, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: "cancel")
    monkeypatch.setattr(cli, "getpass", lambda prompt: pytest.fail("unexpected token prompt"))
    cli.main()
