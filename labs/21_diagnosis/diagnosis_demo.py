"""Run the same synthetic intervention panel and metrics as the audit API."""

from diagnosis import Probe

from rule_replay import db, store
from rule_replay.audit import causes


def demo() -> causes.Report:
    engine = db.make_engine("sqlite://")
    try:
        db.metadata.create_all(engine)
        with engine.begin() as conn:
            store.seed(conn)
            return causes.run(conn)
    finally:
        engine.dispose()


def observations() -> dict[str, tuple[Probe, ...]]:
    return {row.id: causes.observations(row.arms) for row in demo().rows}


if __name__ == "__main__":
    report = demo()
    print(f"실험 {len(report.rows)}개 · 실험당 {len(report.rows[0].arms)}개 조건")
    for row in report.rows:
        print(row.id, row.diagnosis)
    print(report.metrics)
