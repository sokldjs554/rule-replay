"""Build, serve, and verify demo files on disk, over loopback or via HTTPS."""

import argparse
import json
import sys
from dataclasses import asdict
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from subprocess import SubprocessError
from tempfile import TemporaryDirectory
from threading import Thread

from rule_replay.showcase.build import build, verify_site
from rule_replay.showcase.delivery import Target
from rule_replay.showcase.verification import observations, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path, help="새 검증 빌드 폴더")
    mode.add_argument(
        "--verify", type=Path, metavar="SITE", help="현재 커밋과 대조할 정적 파일 폴더"
    )
    mode.add_argument("--serve", type=int, metavar="PORT")
    mode.add_argument("--verify-url", metavar="URL", help="관리 중인 데모의 HTTPS 디렉터리 주소")
    mode.add_argument(
        "--verify-loopback", action="store_true", help="임시 로컬 서버의 실제 응답 검증"
    )
    args = parser.parse_args()
    try:
        if args.verify is not None:
            reference, result = verify_site(args.verify)
            print(json.dumps({"commit": reference.commit, **asdict(result)}, indent=2))
            return 0 if result.matches else 1
        if args.output is not None:
            manifest = build(args.output)
            print(manifest.commit, len(manifest.files), args.output / "site")
            return 0
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / "candidate"
            remote = Target.public(args.verify_url) if args.verify_url is not None else None
            expected = build(output)
            if remote is not None:
                return report(expected, observations(expected, remote), source="https")
            handler = partial(SimpleHTTPRequestHandler, directory=str(output / "site"))
            with ThreadingHTTPServer(("127.0.0.1", args.serve or 0), handler) as server:
                if args.verify_loopback:
                    target = Target("127.0.0.1", "/", server.server_port)
                    thread = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
                    thread.start()
                    try:
                        return report(expected, observations(expected, target), source="loopback")
                    finally:
                        server.shutdown()
                        thread.join()
                print(f"http://127.0.0.1:{server.server_port}/", flush=True)
                server.serve_forever()
    except (OSError, ValueError, SubprocessError) as exc:
        print(f"데모 검증을 완료할 수 없습니다. {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
