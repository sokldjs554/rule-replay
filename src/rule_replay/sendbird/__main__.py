"""Start one ephemeral local demo. Credentials stay in this process."""

import argparse
import socket
import sys
import warnings
from getpass import GetPassWarning, getpass
from secrets import token_urlsafe

import uvicorn

from rule_replay.sendbird.console import ORIGIN, create_console
from rule_replay.sendbird.platform import Platform


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        action="store_true",
        help="전용 Sendbird Chat 테스트 앱에 합성 대화를 전송합니다.",
    )
    args = parser.parse_args()
    call = None
    if args.live:
        if not sys.stdin.isatty():
            parser.error("대화형 터미널에서 실행하세요.")
        print(
            "테스트 앱 전용 · 첫 실행 시 사용자 2명, 비공개 채널 1개, 회차당 메시지 2개(최대 6회)."
        )
        print(
            "메시지와 사용자는 Sendbird에 남습니다. 무료 한도 및 웹훅·봇 연결이 없는지 먼저 확인하세요."
        )
        if input("조건을 확인하고 테스트를 허용하면 TEST 입력 > ").strip() != "TEST":
            return
        try:
            app_id = input("Application ID > ").strip()
            with warnings.catch_warnings():
                warnings.simplefilter("error", GetPassWarning)
                token = getpass("Secondary API token (화면에 표시되지 않음) > ").strip()
            call = Platform(app_id, token)
        except GetPassWarning:
            parser.error("입력 숨김을 지원하는 터미널을 사용하세요.")
        except ValueError as error:
            parser.error(str(error))
    session = token_urlsafe(32)
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", 8766))
            sock.listen()
        except OSError:
            parser.error("로컬 포트 8766을 열 수 없습니다. 기존 실행을 확인하세요.")
        config = uvicorn.Config(
            create_console(call, session), proxy_headers=False, access_log=False
        )
        print("이 컴퓨터에서만 열고 링크를 공유하지 마세요.", flush=True)
        print(f"{ORIGIN}/#{session}", flush=True)
        uvicorn.Server(config).run(sockets=[sock])


if __name__ == "__main__":
    main()
