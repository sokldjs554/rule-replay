"""Race two independent writers against the same version, then retry after unlocking."""

import argparse
import sqlite3
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from threading import Barrier

from reservation import reserve
from reservation_demo import example

from rule_replay.experiments.reservation_inputs import State
from rule_replay.experiments.reservation_trial import read, sandbox, seed


def race(rounds: int, *, same_key: bool) -> Counter:
    first = example()
    requests = (first, first if same_key else replace(first, key="1" * 64))
    counts = Counter()
    with sandbox() as (db, peer), ThreadPoolExecutor(max_workers=2) as pool:
        path = db.execute("PRAGMA database_list").fetchone()[2]
        for _ in range(rounds):
            seed(db, first.binding, State(7, None))
            barrier = Barrier(2, timeout=10)

            def send(request, barrier=barrier):
                with closing(sqlite3.connect(path, timeout=5, autocommit=True)) as conn:
                    if read(conn, request.binding) != State(7, None):
                        raise ValueError("초기 버전 불일치")
                    conn.execute("PRAGMA busy_timeout=0")
                    barrier.wait()
                    return reserve(conn, request), conn.total_changes, request

            results = sorted(pool.map(send, requests), key=lambda item: item[0])
            winner, other = results
            allowed = ("review", "replayed") if same_key else ("review",)
            saved = State(8, winner[2].key)
            if (
                winner[:2] != ("created", 1)
                or other[0] not in allowed
                or other[1] != 0
                or read(peer, first.binding) != saved
            ):
                raise ValueError("접수 건수 또는 저장 상태 불일치")
            baseline = peer.total_changes
            if (
                reserve(peer, winner[2]) != "replayed"
                or peer.total_changes != baseline
                or read(db, first.binding) != saved
            ):
                raise ValueError("응답 유실 후 재전송 불일치")
            counts.update([winner[0], other[0], "retry_ok"])
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=100)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("rounds는 양수여야 합니다.")
    for same in (False, True):
        print(
            "같은 키" if same else "다른 키", args.rounds, dict(race(args.rounds, same_key=same))
        )
