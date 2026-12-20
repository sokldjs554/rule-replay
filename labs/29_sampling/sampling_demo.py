"""임시 메모리 DB로 합성 반품을 재실행한다. 실제 배포와 연결되지 않는다."""

import argparse

from sampling_stats import Trial, assess

from rule_replay import db, store
from rule_replay.release.service import Start, verify


def replay_rows(fault: str = "none") -> tuple[Trial, ...]:
    engine = db.make_engine("sqlite://")
    try:
        db.metadata.create_all(engine)
        with engine.begin() as conn:
            store.seed(conn)
            families = {c.id: c.family for c in store.workspace(conn).cases}
            result = verify(conn, Start(case_id="R10", fault=fault, sample_policy="high_risk"))
            return tuple(
                Trial(
                    f.case_id,
                    families[f.case_id],
                    "development",
                    "violation" if f.violations else "unknown" if f.unknown else "clear",
                )
                for f in result.evidence.findings
            )
    finally:
        engine.dispose()


def hypothetical(n: int) -> tuple[Trial, ...]:
    """계산 연습만을 위한 가상 표본. 서버에는 전송하지 않는다."""
    return tuple(Trial(f"x{i}", f"family{i}", "independent", "clear") for i in range(n))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--score", action="store_true")
    args = parser.parse_args()
    for fault in ("none", "unavailable", "missing"):
        rows = replay_rows(fault)
        target = next(r for r in rows if r.id == "R10")
        print(f"합성 반품 {len(rows)}건 · {fault} · R10 {target.outcome} · {target.source}")
        if args.score:
            print(assess(rows))
    if args.score:
        for n in (298, 299):
            print(f"가정 · 무위반 독립 표본 {n}건", assess(hypothetical(n)))


if __name__ == "__main__":
    main()
