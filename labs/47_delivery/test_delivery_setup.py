"""Exercise the real build and HTTP collector without calling either exercise function."""

import http.client
import io
import json
import ssl
from types import SimpleNamespace

import pytest
from delivery_demo import SCENARIOS, run, simulate

from rule_replay.showcase import delivery
from rule_replay.showcase.build import build
from rule_replay.showcase.delivery import Reply, Target, collect
from rule_replay.showcase.inputs import FILES, MAX_BYTES, Check, Difference


@pytest.fixture(scope="module")
def reference(tmp_path_factory):
    out = tmp_path_factory.mktemp("delivery") / "reference"
    return build(out), out / "site"


@pytest.mark.parametrize("fault", ["ok", "503", "old", "combined", "redirect", "mime"])
def test_real_http_round(reference, fault):
    expected, site = reference
    before = {n: (site / n).read_bytes() for n in FILES}
    with simulate(site, fault) as target:
        row = collect(expected, target)
    assert row.commit == expected.commit
    assert {n: (site / n).read_bytes() for n in FILES} == before
    replies = {name: Reply(name, 200, True, "equal") for name in FILES}
    parity = Check(True, (), ())
    if fault in ("503", "combined"):
        replies["app.js"] = Reply("app.js", 503)
        parity = None
    if fault in ("old", "combined"):
        replies["evidence.json"] = Reply("evidence.json", 200, True, "changed")
        if fault == "old":
            parity = Check(
                False, ("files", "data_commit"), (Difference("evidence.json", "changed"),)
            )
    if fault == "mime":
        replies["demo.css"] = Reply("demo.css", 200, False, "equal")
    if fault == "redirect":
        replies["index.html"] = Reply("index.html", 302)
        parity = None
    assert row.replies == tuple(replies.values())
    assert row.parity == parity


@pytest.mark.parametrize(
    "url",
    [
        "http://example.org/",
        "https://example.org",
        "https://example.org/?key=value",
        "https://example.org/#part",
        "https://example.org/a/../",
        "https://user@example.org/",
        "https://example.org:443/",
        "https://127.0.0.1/",
        "https://localhost/",
        "https://example.org//",
        "https://example.org/\n",
        "https://example.org/%2f/",
    ],
)
def test_url_contract(url):
    with pytest.raises(ValueError):
        Target.public(url)


class Wire:
    def __init__(self, response):
        self.response = response
        self.closed = False

    def request(self, method, path, headers):
        self.requested = method, path, headers

    def makefile(self, mode):
        return io.BytesIO(self.response)

    def getresponse(self):
        if isinstance(self.response, Exception):
            raise self.response
        response = http.client.HTTPResponse(self)
        response.begin()
        return response

    def close(self):
        self.closed = True


def read(monkeypatch, payload, name="app.js"):
    monkeypatch.setattr(delivery, "getproxies_environment", lambda: {})
    wire = Wire(payload)

    def connect(host, timeout):
        assert (host, timeout) == ("example.org", 4)
        return wire

    monkeypatch.setattr(http.client, "HTTPSConnection", connect)
    target = Target.public("https://example.org/demo/")
    try:
        return delivery._read(target, name)
    finally:
        assert wire.closed
        path = "/demo/" if name == "index.html" else "/demo/" + name
        assert wire.requested == (
            "GET",
            path,
            {"Cache-Control": "no-cache", "Accept-Encoding": "identity"},
        )


@pytest.mark.parametrize(
    "name,media",
    [
        ("app.js", "Text/JavaScript; charset=utf-8"),
        ("app.js", "application/javascript"),
        ("index.html", "text/html"),
        ("evidence.json", "application/json"),
        ("demo.css", "text/css"),
        ("mark.svg", "image/svg+xml"),
    ],
)
def test_https_paths_and_headers(monkeypatch, name, media):
    msg = f"HTTP/1.1 200 OK\r\nContent-Type: {media}\r\n\r\nabc".encode()
    assert read(monkeypatch, msg, name) == (Reply(name, 200, True), b"abc")


@pytest.mark.parametrize(
    "error", [TimeoutError(), ConnectionResetError(), http.client.BadStatusLine("bad")]
)
def test_missing_response(monkeypatch, error):
    assert read(monkeypatch, error) == (Reply("app.js", None), None)


def test_tls_verification_fails_closed(monkeypatch):
    with pytest.raises(ValueError, match="인증서"):
        read(monkeypatch, ssl.SSLCertVerificationError())


@pytest.mark.parametrize(
    "extra,body,reply,retained",
    [
        (b"Content-Length: 3\r\n", b"ab", Reply("app.js", 200, True), False),
        (b"Content-Encoding: gzip\r\n", b"abc", Reply("app.js", 200, False), False),
        (b"", b"x" * MAX_BYTES, Reply("app.js", 200, True), True),
        (b"", b"x" * (MAX_BYTES + 1), Reply("app.js", 200, True, "oversize"), False),
    ],
    ids=["short", "encoding", "limit", "oversize"],
)
def test_transfer_limits(monkeypatch, extra, body, reply, retained):
    msg = b"HTTP/1.1 200 OK\r\nContent-Type: text/javascript\r\n" + extra + b"\r\n" + body
    assert read(monkeypatch, msg) == (reply, body if retained else None)


def test_demo_evidence_without_solution(tmp_path, capsys):
    args = SimpleNamespace(url=None, scenario="recover", check=False)
    assert run(args, tmp_path / "build") == 0
    output = json.loads(capsys.readouterr().out)
    assert output["source"] == "loopback" and output["decision"] is None
    assert [p["replies"][0]["status"] for p in output["rounds"]] == [503, 200, 200]
    assert len(SCENARIOS) == 8
