"""Exercise the release operator's CLI without contacting an outside service."""

import http.client
import io
import json
import ssl
import sys
from itertools import product

import pytest

from rule_replay.showcase import __main__ as cli
from rule_replay.showcase import delivery, verification
from rule_replay.showcase.delivery import MEDIA, Decision, Probe, Reply
from rule_replay.showcase.delivery_check import summarize
from rule_replay.showcase.inputs import FILES, Check

URL = "https://demo.example.org/private-test-path/"


def invoke(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["showcase", *args])
    return cli.main()


def test_loopback_reads_ten_responses(monkeypatch, capsys):
    def no_remote(*args, **kwargs):
        pytest.fail("loopback must never contact an external service")

    monkeypatch.setattr(http.client, "HTTPSConnection", no_remote)
    assert invoke(monkeypatch, "--verify-loopback") == 0
    output = json.loads(capsys.readouterr().out)
    assert output["source"] == "loopback"
    assert output["commit"] == verification.revision()
    assert output["decision"] == dict(state="verified", streak=2, first_block=None)
    assert len(output["rounds"]) == 2
    for row in output["rounds"]:
        assert row["parity"]["matches"]
        assert row["result"] == dict(state="clean", blocked=[], retry=[])
        assert {r["name"] for r in row["replies"] if r["status"] == 200} == set(FILES)


@pytest.fixture(scope="module")
def reference(tmp_path_factory):
    root = tmp_path_factory.mktemp("http") / "build"
    manifest = cli.build(root)
    return manifest, {n: (root / "site" / n).read_bytes() for n in FILES}


@pytest.fixture
def wire(reference, monkeypatch):
    monkeypatch.setattr(delivery, "getproxies_environment", lambda: {})
    manifest, data = reference
    calls = []
    waits = []
    faults = []

    class Server:
        def __init__(self, host, timeout):
            assert host == "demo.example.org" and timeout == 4

        def request(self, method, path, headers):
            assert method == "GET" and path.startswith("/private-test-path/")
            self.name = path.removeprefix("/private-test-path/") or "index.html"
            self.fault = faults[len(calls) // len(FILES)]
            calls.append(self.name)

        def getresponse(self):
            if self.fault == "certificate":
                raise ssl.SSLCertVerificationError()
            response = http.client.HTTPResponse(self)
            response.begin()
            return response

        def makefile(self, mode):
            name = self.name
            body = data[name]
            status = 200
            mime = sorted(MEDIA[name])[0]
            if name == "app.js" and self.fault in ("503", "both"):
                status = 503
                body = b"private upstream diagnostics"
            if name == "evidence.json" and self.fault in ("both", "stale"):
                body = b'{"commit":"old","read_only":false,"release_evidence":true}'
            if self.fault == "mime" and name == "demo.css":
                mime = "text/plain"
            head = f"HTTP/1.1 {status} Test\r\nContent-Type: {mime}\r\nContent-Length: {len(body)}\r\n\r\n"
            return io.BytesIO(head.encode() + body)

        def close(self):
            pass

    monkeypatch.setattr(http.client, "HTTPSConnection", Server)
    monkeypatch.setattr(cli, "build", lambda root: manifest)
    monkeypatch.setattr(verification, "sleep", waits.append)
    return faults, calls, waits


@pytest.mark.parametrize(
    "script,code,state,streak,block",
    [
        (["ok", "ok"], 0, "verified", 2, None),
        (["503", "ok", "ok"], 0, "verified", 2, None),
        (["ok", "503", "ok", "503", "ok"], 2, "inconclusive", 1, None),
        (["503"] * 5, 2, "inconclusive", 0, None),
        (["ok", "stale"], 1, "blocked", 0, 2),
        (["both"], 1, "blocked", 0, 1),
        (["mime"], 1, "blocked", 0, 1),
    ],
)
def test_https_stop_and_report(monkeypatch, capsys, wire, script, code, state, streak, block):
    faults, calls, waits = wire
    faults.extend(script)
    assert invoke(monkeypatch, "--verify-url", URL) == code
    captured = capsys.readouterr()
    assert not captured.err
    assert "private" not in captured.out and "example.org" not in captured.out
    output = json.loads(captured.out)
    assert output["source"] == "https"
    assert output["decision"] == dict(state=state, streak=streak, first_block=block)
    assert calls == list(FILES) * len(script)
    assert waits == [2] * (len(script) - 1)
    last = output["rounds"][-1]
    if script[-1] == "both":
        assert last["parity"] is None
        assert last["result"] == dict(state="block", blocked=["evidence.json"], retry=["app.js"])
    if script[-1] == "stale":
        assert last["parity"]["reasons"] == ["files", "data_commit", "mode"]
    if script[-1] == "mime":
        assert last["parity"]["matches"] and last["result"]["blocked"] == ["demo.css"]


@pytest.mark.parametrize("issue", ["revision", "certificate", "address"])
def test_failed_check_never_prints_success(monkeypatch, capsys, wire, issue):
    faults, calls, waits = wire
    faults.append(issue)
    if issue == "revision":
        monkeypatch.setattr(verification, "revision", lambda: "other")
    url = URL + "?token=hidden" if issue == "address" else URL
    assert invoke(monkeypatch, "--verify-url", url) == 2
    captured = capsys.readouterr()
    assert not captured.out and captured.err and "hidden" not in captured.err
    assert not waits and len(calls) == {"revision": 5, "certificate": 1, "address": 0}[issue]


def test_all_history_shapes_against_suffix_and_first_occurrence():
    clean = tuple(Reply(n, 200, True, "equal") for n in FILES)
    sha = "3" * 40
    cases = {
        "C": Probe(sha, clean, Check(True, (), ())),
        "R": Probe(sha, (Reply(FILES[0], 429), *clean[1:]), None),
        "B": Probe(sha, (Reply(FILES[0], 404), *clean[1:]), None),
    }
    for length in range(1, 6):
        for sequence in product("CRB", repeat=length):
            pattern = "".join(sequence)
            streak = length - len(pattern.rstrip("C"))
            first = pattern.find("B") + 1 or None
            state = "inconclusive" if length == 5 else "pending"
            if pattern.endswith("CC"):
                state = "verified"
            if first:
                state = "blocked"
            assert summarize(tuple(cases[c] for c in sequence)) == Decision(
                state, streak, first
            ), pattern


def test_https_proxy_and_bypass(monkeypatch):
    target = delivery.Target.public(URL)
    for name in ("HTTPS_PROXY", "https_proxy", "no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example.org:8123")
    connection = target.connect()
    assert (connection.host, connection.port) == ("proxy.example.org", 8123)
    assert (connection._tunnel_host, connection._tunnel_port) == (target.host, 443)
    monkeypatch.setenv("NO_PROXY", ".example.org")
    direct = target.connect()
    assert (direct.host, direct.port, direct._tunnel_host) == (target.host, 443, None)
    monkeypatch.setenv("https_proxy", "http://local-proxy.example.org")
    monkeypatch.delenv("NO_PROXY")
    assert target.connect().port == 80
    local = delivery.Target("127.0.0.1", "/", 3192).connect()
    assert (local.host, local.port) == ("127.0.0.1", 3192)


@pytest.mark.parametrize(
    "address",
    [
        "http://user:hidden@proxy.example.org/",
        "https://proxy.example.org/",
        "http://proxy.example.org:99999/",
        "http://proxy.example.org/?token=hidden",
        "http://proxy.example.org/unexpected",
    ],
)
def test_unsupported_proxy_stops_without_exposing_secrets(monkeypatch, address):
    monkeypatch.setattr(delivery, "getproxies_environment", lambda: {"https": address})
    with pytest.raises(ValueError, match="HTTPS_PROXY") as error:
        delivery.Target.public(URL).connect()
    assert address not in str(error.value) and "hidden" not in str(error.value)
