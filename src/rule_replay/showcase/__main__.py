"""Build a local candidate or serve a disposable copy on loopback."""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from rule_replay.showcase.build import build


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument("--serve", type=int, metavar="PORT")
    args = parser.parse_args()
    if args.output is not None:
        manifest = build(args.output)
        print(manifest.commit, len(manifest.files), args.output / "site")
        return
    with TemporaryDirectory() as tmp:
        output = Path(tmp) / "candidate"
        build(output)
        handler = partial(SimpleHTTPRequestHandler, directory=str(output / "site"))
        with ThreadingHTTPServer(("127.0.0.1", args.serve), handler) as server:
            print(f"http://127.0.0.1:{server.server_port}/", flush=True)
            server.serve_forever()


if __name__ == "__main__":
    main()
