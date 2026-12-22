"""Build, independently verify or serve a disposable demo on loopback."""

import argparse
import json
import sys
from dataclasses import asdict
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from subprocess import SubprocessError
from tempfile import TemporaryDirectory

from rule_replay.showcase.build import build, verify_site


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path, help="새 검증 빌드 폴더")
    mode.add_argument(
        "--verify", type=Path, metavar="SITE", help="현재 커밋과 대조할 정적 파일 폴더"
    )
    mode.add_argument("--serve", type=int, metavar="PORT")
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
            build(output)
            handler = partial(SimpleHTTPRequestHandler, directory=str(output / "site"))
            with ThreadingHTTPServer(("127.0.0.1", args.serve), handler) as server:
                print(f"http://127.0.0.1:{server.server_port}/", flush=True)
                server.serve_forever()
    except (OSError, ValueError, SubprocessError) as exc:
        print(f"데모 검증을 완료할 수 없습니다. {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
