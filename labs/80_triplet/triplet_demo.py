"""Preview the same evidence as the follow-up API using an isolated in-memory workspace."""

import argparse

from rule_replay import db, store
from rule_replay.audit import causes
from rule_replay.audit.diagnosis import Probe


def evidence() -> tuple[Probe, ...]:
    engine = db.make_engine("sqlite://")
    try:
        db.metadata.create_all(engine)
        with engine.begin() as conn:
            store.seed(conn)
            report = causes.followup(conn, "X20")
            return causes.observations(report.initial + report.additional)
    finally:
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--judge", action="store_true", help="구현한 판정 함수 실행")
    args = parser.parse_args()
    rows = evidence()
    for row in rows:
        print(" + ".join(row.fixed) or "교체 전", row.result)
    if args.judge:
        from triplet import judge

        print(judge(rows))
