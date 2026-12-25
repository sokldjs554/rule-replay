"""Inspect lab 65 fixtures, verify the transport, or replay a learner submission."""

import argparse
import os
import secrets
import subprocess
import time
from collections import Counter
from contextlib import contextmanager, nullcontext

from rule_replay.experiments import reconcile_pg
from rule_replay.experiments.reconcile_inputs import Decision
from rule_replay.experiments.reconcile_trial import (
    CASES,
    Script,
    example,
    execute,
    replay,
    requests,
    snapshot,
)


@contextmanager
def local_postgres():
    """Start a disposable loopback-only PostgreSQL 17 instance. No app DB or volume."""
    secret = secrets.token_hex(24)

    def docker(*args):
        return subprocess.check_output(
            ["docker", *args], env={**os.environ, "POSTGRES_PASSWORD": secret}, text=True
        ).strip()

    cid = docker(
        "run",
        "--rm",
        "-d",
        "--tmpfs",
        "/var/lib/postgresql/data",
        "--publish",
        "127.0.0.1::5432",
        "-e",
        "POSTGRES_USER=ci",
        "-e",
        "POSTGRES_DB=replay_test",
        "-e",
        "POSTGRES_PASSWORD",
        "postgres:17-alpine",
    )
    try:
        port = int(docker("port", cid, "5432/tcp").rsplit(":", 1)[1])
        for _ in range(60):
            if (
                subprocess.run(
                    [
                        "docker",
                        "exec",
                        cid,
                        "pg_isready",
                        "-h",
                        "127.0.0.1",
                        "-U",
                        "ci",
                        "-d",
                        "replay_test",
                    ],
                    stdout=subprocess.DEVNULL,
                    check=False,
                ).returncode
                == 0
            ):
                break
            time.sleep(0.5)
        else:
            raise TimeoutError("PostgreSQL 시작 시간 초과")
        with reconcile_pg.sandbox(port, secret) as db:
            yield db
    finally:
        docker("stop", "--time", "3", cid)


def _exercise_case(transport, item, case):
    """Read the fixed test script verbatim. Do not implement any recovery decisions."""
    seen = []

    def driver(_item, probe, retry):
        for op in case.calls:
            try:
                seen.append(probe() if op == "probe" else retry())
            except TimeoutError:
                seen.append("timeout")
            except BlockingIOError:
                seen.append("locked")
        return Decision("review", "unverified")

    record = execute(item, case, transport, driver)
    if set(record.errors) - {"decision"}:
        raise ValueError(case.name)
    if case.calls:
        first = "locked" if case.start == "pending" else snapshot(item, case.start)
        if seen[0] != ("timeout" if case.timeout_at == 1 else first):
            raise ValueError(case.name)
    if "retry" in case.calls:
        if seen[1] != ("timeout" if case.effect.startswith("lost-") else None):
            raise ValueError(case.name)
        if seen[2] != ("timeout" if case.timeout_at == 2 else snapshot(item, case.final)):
            raise ValueError(case.name)
    return seen, record.writes


def exercise_transport(transport, batch):
    counts = Counter()
    for item in batch:
        for case in CASES:
            seen, writes = _exercise_case(transport, item, case)
            counts["cases"] += 1
            counts["locked"] += seen.count("locked")
            counts["writes"] += writes
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="작성한 복구 함수 실행")
    parser.add_argument("--replay", action="store_true", help="실습 64의 두 입력 집단 재생")
    parser.add_argument("--postgres", action="store_true", help="일회용 Docker PostgreSQL 실행")
    args = parser.parse_args()
    if args.check:
        from reconcile import recover
    with local_postgres() if args.postgres else nullcontext(Script()) as transport:
        failed = 0
        for label in ("0.5B", "1.5B") if args.replay else ("예제",):
            batch = requests(label) if args.replay else (example(),)
            print(
                type(transport).__name__, "환경 검사", dict(exercise_transport(transport, batch))
            )
            print(
                label,
                "입력",
                len(batch),
                "조건",
                len(CASES),
                "기대 판정",
                dict(Counter(c.expected.action for _ in batch for c in CASES)),
            )
            if args.check:
                rows = replay(batch, transport, recover)
                issues = Counter((r.scenario, r.errors) for r in rows if r.errors)
                failed += issues.total()
                print(
                    "실제 판정",
                    dict(Counter(r.result.action for r in rows)),
                    "재시도",
                    sum(r.calls.count("retry") for r in rows),
                    "재시도 커밋",
                    sum(r.writes for r in rows),
                    "불일치",
                    issues.total(),
                )
                for (name, errors), n in issues.items():
                    print(name, errors, n)
        if failed:
            raise SystemExit("복구 결과를 확인하세요.")


if __name__ == "__main__":
    main()
