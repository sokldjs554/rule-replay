"""Read the five demo resources. Never follow redirects, retain cookies or log payloads."""

import http.client
import re
import ssl
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from urllib.parse import urlsplit
from urllib.request import getproxies_environment, proxy_bypass_environment

from rule_replay.showcase.inputs import MAX_BYTES, Check, Manifest, asset, observe
from rule_replay.showcase.parity import check_build

MEDIA = {
    "app.js": {"application/javascript", "text/javascript"},
    "demo.css": {"text/css"},
    "evidence.json": {"application/json"},
    "index.html": {"text/html"},
    "mark.svg": {"image/svg+xml"},
}
Body = Literal["equal", "changed", "oversize", "unavailable"]
MAX_ROUNDS = 5


@dataclass(frozen=True)
class Reply:
    name: str
    status: int | None
    media_ok: bool | None = None
    body: Body = "unavailable"


@dataclass(frozen=True)
class Probe:
    commit: str
    replies: tuple[Reply, ...]
    parity: Check | None


@dataclass(frozen=True)
class RoundResult:
    state: Literal["clean", "retry", "block"]
    blocked: tuple[str, ...]
    retry: tuple[str, ...]


@dataclass(frozen=True)
class Decision:
    state: Literal["verified", "pending", "inconclusive", "blocked"]
    streak: int
    first_block: int | None


@dataclass(frozen=True)
class Target:
    """Operator-selected destination for the local CLI only."""

    host: str
    prefix: str
    loopback_port: int | None = None

    @classmethod
    def public(cls, url: str) -> "Target":
        # Require a directory URL so relative browser asset paths resolve identically.
        if not re.fullmatch(r"https://[a-zA-Z0-9.-]+/(?:[a-zA-Z0-9_-]+/)*", url):
            raise ValueError("HTTPS 디렉터리 주소를 입력하세요. 마지막 /가 필요합니다.")
        parts = urlsplit(url)
        host = parts.hostname or ""
        if not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}", host):
            raise ValueError("공개 데모의 도메인 이름이 필요합니다.")
        return cls(host, parts.path)

    def connect(self) -> http.client.HTTPConnection:
        if self.loopback_port is not None:
            return http.client.HTTPConnection("127.0.0.1", self.loopback_port, timeout=4)
        proxies = getproxies_environment()
        proxy = proxies.get("https")
        if not proxy or proxy_bypass_environment(self.host, proxies):
            return http.client.HTTPSConnection(self.host, timeout=4)

        # Tunnel the TLS session to the demo host. Never forward credentials to a proxy.
        try:
            endpoint = urlsplit(proxy)
            if (
                endpoint.scheme != "http"
                or not endpoint.hostname
                or endpoint.username is not None
                or endpoint.path not in ("", "/")
                or endpoint.query
                or endpoint.fragment
                or endpoint.port == 0
            ):
                raise ValueError
            port = endpoint.port or 80
        except ValueError:
            raise ValueError(
                "HTTPS_PROXY에는 인증 정보가 없는 HTTP 프록시 주소를 지정하세요."
            ) from None
        connection = http.client.HTTPSConnection(endpoint.hostname, port, timeout=4)
        connection.set_tunnel(self.host, 443)
        return connection


def _read(target: Target, name: str) -> tuple[Reply, bytes | None]:
    path = target.prefix + ("" if name == "index.html" else name)
    connection = target.connect()
    status = media_ok = None
    try:
        connection.request(
            "GET", path, headers={"Cache-Control": "no-cache", "Accept-Encoding": "identity"}
        )
        with connection.getresponse() as response:
            status = response.status
            if status != 200:
                return Reply(name, status), None
            mime = response.getheader("Content-Type", "").partition(";")[0].strip().lower()
            media_ok = mime in MEDIA[name]
            if response.getheader("Content-Encoding", "identity").strip().lower() != "identity":
                return Reply(name, status, False), None
            content = response.read(MAX_BYTES + 1)
            if len(content) > MAX_BYTES:
                return Reply(name, status, media_ok, "oversize"), None
            if response.length:
                return Reply(name, status, media_ok), None
            return Reply(name, status, media_ok), content
    except ssl.SSLCertVerificationError:
        raise ValueError("서버 인증서를 검증할 수 없습니다.") from None
    except (OSError, http.client.HTTPException):
        return Reply(name, status, media_ok), None
    finally:
        connection.close()


def collect(expected: Manifest, target: Target) -> Probe:
    """Preserve proven differences even if another request in the same round failed."""
    replies = []
    with TemporaryDirectory() as tmp:
        site = Path(tmp)
        complete = True
        for original in expected.files:
            name = original.name
            reply, data = _read(target, name)
            if data is None:
                complete = False
            else:
                (site / name).write_bytes(data)
                same = asset(name, data) == original
                reply = Reply(name, reply.status, reply.media_ok, "equal" if same else "changed")
            replies.append(reply)
        parity = check_build(expected, observe(site)) if complete else None
    return Probe(expected.commit, tuple(replies), parity)
