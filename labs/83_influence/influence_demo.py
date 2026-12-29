"""새 메모리 DB에서 동일한 실행의 두 가지 채점 결과를 읽는다."""

import argparse

from influence_inputs import Trial

from rule_replay import db, store
from rule_replay.audit import verdicts


def load() -> tuple[Trial, ...]:
    engine = db.make_engine("sqlite://")
    try:
        with engine.begin() as conn:
            db.metadata.create_all(conn)
            store.seed(conn)
            return tuple(
                Trial(
                    r.reference.id,
                    r.reference.case_id,
                    r.previous == r.reference.expected,
                    r.versioned == r.reference.expected,
                )
                for r in verdicts.run(conn).rows
            )
    finally:
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assess", action="store_true")
    args = parser.parse_args()
    trials = load()
    for row in trials:
        print(row)
    print(f"실행 {len(trials)}건 · 원본 {len({r.case_id for r in trials})}건")
    if args.assess:
        from influence import assess

        print(assess(trials))
