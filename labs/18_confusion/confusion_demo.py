"""Generate the same two inputs as the audit UI in a disposable database."""

from confusion import Sample, score_verdicts

from rule_replay import db, store
from rule_replay.audit.verdicts import run


def observations():
    engine = db.make_engine("sqlite://")
    try:
        db.metadata.create_all(engine)
        with engine.begin() as conn:
            store.seed(conn)
            rows = run(conn).rows
        previous = tuple(Sample(r.reference.id, r.reference.expected, r.previous) for r in rows)
        versioned = tuple(Sample(r.reference.id, r.reference.expected, r.versioned) for r in rows)
        return previous, versioned
    finally:
        engine.dispose()


def main():
    previous, versioned = observations()
    print(f"합성 실행 {len(previous)}건 · 구정책 고정 / 판본별 기준")
    print(previous[0])
    print(versioned[0])
    try:
        for name, rows in [("구정책 고정", previous), ("판본별 기준", versioned)]:
            print(name, score_verdicts(rows))
    except NotImplementedError as exc:
        print(exc)


if __name__ == "__main__":
    main()
