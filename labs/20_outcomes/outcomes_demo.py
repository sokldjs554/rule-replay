"""Replay the same 24 trials used in the resolution audit."""

from typing import get_args

from outcomes import Sample, score_outcomes

from rule_replay import db, store
from rule_replay.audit.resolutions import Method, run


def observations() -> dict[Method, tuple[Sample, ...]]:
    engine = db.make_engine("sqlite://")
    try:
        db.metadata.create_all(engine)
        with engine.begin() as conn:
            store.seed(conn)
            rows = run(conn).rows
        return {
            method: tuple(
                Sample(row.reference.id, row.reference.expected, row.predictions[method])
                for row in rows
            )
            for method in get_args(Method)
        }
    finally:
        engine.dispose()


if __name__ == "__main__":
    inputs = observations()
    for method, rows in inputs.items():
        print(method, len(rows), rows[0])
    try:
        for method, rows in inputs.items():
            print(method, score_outcomes(rows))
    except NotImplementedError as exc:
        print(exc)
