"""Collect bounded HTTP evidence for lab 47. All scenarios stay on loopback."""

import argparse
import json
import sys
import time
from contextlib import contextmanager
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from subprocess import SubprocessError
from tempfile import TemporaryDirectory
from threading import Thread

from delivery import classify_round, summarize

from rule_replay.showcase.build import build, revision
from rule_replay.showcase.delivery import MAX_ROUNDS, MEDIA, Target, collect
from rule_replay.showcase.inputs import FILES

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


def run(args, root):
    remote = Target.public(args.url) if args.url is not None else None
    expected = build(root)
    history = []
    rounds = []
    decision = None
    faults = SCENARIOS[args.scenario] if remote is None else (None,) * MAX_ROUNDS
    for fault in faults:
        if remote is None:
            with simulate(root / "site", fault) as target:
                probe = collect(expected, target)
        else:
            if history:
                time.sleep(2)
            probe = collect(expected, remote)
        history.append(probe)
        row = asdict(probe)
        rounds.append(row)
        if args.check:
            row["result"] = asdict(classify_round(probe))
            decision = summarize(tuple(history))
            if decision.state != "pending":
                break
        elif remote is not None:
            break
    if revision() != expected.commit:
        raise ValueError("관측 중 Git 커밋이 변경됐습니다.")
    print(
        json.dumps(
            {
                "source": "https" if remote else "loopback",
                "rounds": rounds,
                "decision": asdict(decision) if decision else None,
            },
            indent=2,
        )
    )
    if decision is None or decision.state == "verified":
        return 0
    return 1 if decision.state == "blocked" else 2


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
    except (OSError, ValueError, SubprocessError, NotImplementedError) as error:
        print(f"관측 또는 판정을 완료할 수 없습니다. {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
