"""Collect bounded HTTP evidence for lab 47. All scenarios stay on loopback."""

import argparse
import json
import sys
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from subprocess import SubprocessError
from tempfile import TemporaryDirectory
from threading import Thread

from rule_replay.showcase.build import build
from rule_replay.showcase.delivery import MAX_ROUNDS, MEDIA, Target, collect
from rule_replay.showcase.inputs import FILES
from rule_replay.showcase.verification import observations, report

SCENARIOS = {
    "clean": ("ok", "ok"),
    "recover": ("503", "ok", "ok"),
    "interrupted": ("ok", "503", "ok", "503", "ok"),
    "outage": ("503",) * MAX_ROUNDS,
    "stale": ("ok", "old"),
    "combined": ("combined",),
    "redirect": ("redirect",),
    "wrong_type": ("mime",),
}


@contextmanager
def simulate(site: Path, fault: str):
    """Respond from an immutable local build. Faults affect only the HTTP response."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            name = self.path.removeprefix("/") or "index.html"
            if name not in FILES:
                self.send_error(404)
                return
            if name == "app.js" and fault in ("503", "combined"):
                self.send_error(503)
                return
            if name == "index.html" and fault == "redirect":
                self.send_response(302)
                self.send_header("Location", "/other")
                self.end_headers()
                return
            payload = (site / name).read_bytes()
            mime = sorted(MEDIA[name])[0]
            if name == "evidence.json" and fault in ("old", "combined"):
                sha = json.loads(payload)["commit"].encode()
                other = sha[:-1] + (b"0" if sha[-1:] != b"0" else b"1")
                payload = payload.replace(sha, other)
            if name == "demo.css" and fault == "mime":
                mime = "text/plain"
            self.send_response(200)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield Target("127.0.0.1", "/", server.server_port)
        finally:
            server.shutdown()
            thread.join()


def simulated_probes(expected, site, scenario):
    for fault in SCENARIOS[scenario]:
        with simulate(site, fault) as target:
            probe = collect(expected, target)
        yield probe


def run(args, root):
    remote = Target.public(args.url) if args.url is not None else None
    expected = build(root)
    if remote is not None:
        return report(expected, observations(expected, remote), source="https", check=args.check)
    probes = simulated_probes(expected, root / "site", args.scenario)
    return report(expected, probes, source="loopback", check=args.check)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--scenario", choices=SCENARIOS, default="clean")
    group.add_argument("--url", help="직접 관리하는 읽기 전용 데모의 HTTPS 디렉터리 URL")
    parser.add_argument("--check", action="store_true", help="직접 작성한 두 함수 실행")
    args = parser.parse_args()
    try:
        with TemporaryDirectory() as tmp:
            return run(args, Path(tmp) / "reference")
    except (OSError, ValueError, SubprocessError) as error:
        print(f"관측 또는 판정을 완료할 수 없습니다. {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
