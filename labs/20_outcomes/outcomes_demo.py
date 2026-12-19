"""Replay the same 24 trials used in the resolution audit."""

from outcomes import Sample

from rule_replay import db, store
from rule_replay.audit.resolutions import Method, Report, run, samples


def demo() -> Report:
    engine = db.make_engine("sqlite://")
    try:
        db.metadata.create_all(engine)
        with engine.begin() as conn:
            store.seed(conn)
            return run(conn)
    finally:
        engine.dispose()


def observations() -> dict[Method, tuple[Sample, ...]]:
    return samples(demo().rows)


if __name__ == "__main__":
    report = demo()
    for method, rows in samples(report.rows).items():
        print(method, len(rows), rows[0])
    for method, scores in report.metrics.items():
        print(method, scores)
