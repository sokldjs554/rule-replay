"""Use the same claim evidence and predictions as the audit dashboard."""

from detection import Sample, score_detection

from rule_replay import db, store
from rule_replay.audit.claims import Method, run, samples


def observations() -> dict[Method, tuple[Sample, ...]]:
    engine = db.make_engine("sqlite://")
    try:
        db.metadata.create_all(engine)
        with engine.begin() as conn:
            store.seed(conn)
            rows = run(conn).rows
        return samples(rows)
    finally:
        engine.dispose()


if __name__ == "__main__":
    inputs = observations()
    for method, rows in inputs.items():
        print(method, len(rows), next(r for r in rows if r.id == "C06"))
    for method, rows in inputs.items():
        print(method, score_detection(rows))
