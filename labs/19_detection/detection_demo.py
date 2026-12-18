"""Use the same claim evidence and predictions as the audit dashboard."""

from detection import Sample, score_detection

from rule_replay import db, store
from rule_replay.audit.claims import Method, Row, run


def sample(row: Row, method: Method) -> Sample:
    ref = row.reference
    pred = row.predictions[method]
    return Sample(
        ref.id,
        ref.label,
        pred.label,
        ref.kind == "completed",
        (ref.start, ref.end),
        (pred.start, pred.end),
        ref.source_ids,
        pred.source_ids,
    )


def observations() -> dict[Method, tuple[Sample, ...]]:
    engine = db.make_engine("sqlite://")
    try:
        db.metadata.create_all(engine)
        with engine.begin() as conn:
            store.seed(conn)
            rows = run(conn).rows
        return {
            method: tuple(sample(row, method) for row in rows)
            for method in ("rules", "model", "hybrid")
        }
    finally:
        engine.dispose()


if __name__ == "__main__":
    inputs = observations()
    for method, rows in inputs.items():
        print(method, len(rows), next(r for r in rows if r.id == "C06"))
    try:
        for method, rows in inputs.items():
            print(method, score_detection(rows))
    except NotImplementedError as exc:
        print(exc)
