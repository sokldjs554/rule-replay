"""Run the synthetic intervention panel, passing only replacements and outcomes."""

from diagnosis import Probe, diagnose

from rule_replay import db, store
from rule_replay.audit.causes import run


def observations() -> dict[str, tuple[Probe, ...]]:
    engine = db.make_engine("sqlite://")
    try:
        db.metadata.create_all(engine)
        with engine.begin() as conn:
            store.seed(conn)
            report = run(conn)
        return {
            row.id: tuple(Probe(arm.fixed, arm.result) for arm in row.arms) for row in report.rows
        }
    finally:
        engine.dispose()


if __name__ == "__main__":
    inputs = observations()
    print(f"실험 {len(inputs)}개 · 실험당 {len(inputs['X01'])}개 조건")
    for probe in inputs["X01"][:3]:
        print(probe)
    for key, probes in inputs.items():
        try:
            print(key, diagnose(probes))
        except NotImplementedError as exc:
            print(exc)
            break
