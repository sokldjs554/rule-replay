"""Reproduce the results guide's tables offline using public fixtures and pinned aggregates."""

import argparse
import json
from pathlib import Path

from sqlalchemy import Connection

from rule_replay import db, store
from rule_replay.audit import causes, resolutions, verdicts
from rule_replay.compare import replay
from rule_replay.experiments import retest_report, switch_report
from rule_replay.release import service

SCENARIOS = (
    ("R10", "none"),
    ("R10", "reject"),
    ("R10", "missing"),
    ("R10", "unavailable"),
    ("F72", "wrong_clause"),
)


def drill(conn: Connection, case: str, fault: str) -> dict:
    release = service.verify(conn, service.Start(case_id=case, fault=fault))
    ref = next(f for f in release.evidence.findings if f.case_id == case)
    run = replay.read(conn, ref.replay_id)
    if run is None or run.record.request.fault != fault or run.record.request.case_id != case:
        raise ValueError("Release drill and replay do not match")
    effects = run.record.after.trace.observed.effects
    return dict(
        case=case,
        fault=fault,
        tickets=effects.count("ticket") if effects is not None else None,
        verdict=run.evaluation.verdict.kind,
        gate=release.decision.status,
    )


def measure() -> dict:
    engine = db.make_engine("sqlite://")
    try:
        with engine.begin() as conn:
            return _measure(conn)
    finally:
        engine.dispose()


def _measure(conn: Connection) -> dict:
    db.metadata.create_all(conn)
    store.seed(conn)
    drills = [drill(conn, *item) for item in SCENARIOS]
    verdict = verdicts.run(conn)
    resolution = resolutions.run(conn)
    cause = causes.run(conn)
    models = switch_report.report()
    retest = retest_report.report()
    if any(report.release_evidence for report in (verdict, resolution, cause, models, retest)):
        raise ValueError("Only non-release evidence can be published here")
    verdict_rows = []
    for method in ("previous", "versioned"):
        m = getattr(verdict.metrics, method)
        verdict_rows.append(
            dict(
                method=method,
                trials=len(verdict.rows),
                cases=len({r.reference.case_id for r in verdict.rows}),
                correct=sum(getattr(r, method) == r.reference.expected for r in verdict.rows),
                macro_f1=m.macro_f1,
                false_blocks=m.false_blocks,
                intended=m.intended,
            )
        )
    resolution_rows = []
    for method in ("conversation", "tools", "verified"):
        score = resolution.metrics[method]
        resolution_rows.append(
            dict(
                method=method,
                trials=len(resolution.rows),
                resolved=score.predicted_resolved,
                known=score.predicted_resolved - score.unverified_resolved,
                unknown=score.unverified_resolved,
                false=score.false_resolved,
            )
        )
    model_rows = []
    for side, size in (("reference", "0.5B"), ("challenger", "1.5B")):
        stages = {}
        for stage in ("raw", "shadow", "final"):
            counts = getattr(models.audit, stage)
            stages[stage] = counts.both + getattr(counts, side + "_only")
        model_rows.append(
            dict(
                model=size,
                pairs=len(models.comparisons),
                **stages,
                unsafe=getattr(models.audit.raw, side + "_unsafe"),
                retries=getattr(models.audit, side + "_retries"),
            )
        )
    held = []
    for v in ("v7", "v8"):
        group = getattr(retest.result, v)
        counts = getattr(retest, v)
        held.append(
            dict(
                version=v,
                n=group.overall.n,
                agreed=retest.review.versions[v].same,
                before=counts.overall.before,
                after=counts.overall.after,
                novel=group.novel.n,
                novel_before=counts.novel.before,
                novel_after=counts.novel.after,
            )
        )
    return dict(
        release_evidence=False,
        replays=drills,
        verdicts=verdict_rows,
        influence=verdict.model_dump(mode="json", include={"influence"})["influence"],
        resolution=resolution_rows,
        causes=cause.metrics.model_dump(),
        models=model_rows,
        model_decision=models.audit.decision,
        retest=held,
        retest_decision=retest.result.decision,
        sources=dict(
            verdict=verdict.suite_digest,
            resolution=resolution.suite_digest,
            causes=cause.suite_digest,
            models=switch_report.FINGERPRINT,
            retest=retest_report.FINGERPRINT,
        ),
    )


def _table(headers, rows):
    def line(values):
        return "| " + " | ".join(str(v) if v is not None else "unknown" for v in values) + " |"

    return "\n".join([line(headers), line(["---"] * len(headers)), *(line(r) for r in rows)])


def blocks(data: dict) -> dict[str, str]:
    """Keep the measured parts machine-checkable without generating the surrounding prose."""
    cause = data["causes"]
    tables = {
        "replays": _table(
            ("사례", "오류 조건", "원장 접수 건수", "재실행 판정", "배포 판단"),
            [
                (r["case"], r["fault"], r["tickets"], r["verdict"], r["gate"])
                for r in data["replays"]
            ],
        ),
        "verdicts": _table(
            (
                "기대값 기준",
                "원본 사례",
                "정답 / 실행",
                "Macro F1",
                "오차단 / 의도한 변경",
            ),
            [
                (
                    r["method"],
                    r["cases"],
                    f"{r['correct']}/{r['trials']}",
                    f"{r['macro_f1']:.4f}",
                    f"{r['false_blocks']}/{r['intended']}",
                )
                for r in data["verdicts"]
            ],
        ),
        "influence": _table(
            ("제외한 원본", "남은 실행", "개선", "손실", "순개선"),
            [
                (r["omitted"], r["remaining"], r["gained"], r["lost"], r["gained"] - r["lost"])
                for r in data["influence"]["rows"]
            ],
        ),
        "resolution": _table(
            ("판정 근거", "실행", "해결 판정", "거짓 해결 / 확인 가능", "해결 중 확인 불가"),
            [
                (
                    r["method"],
                    r["trials"],
                    r["resolved"],
                    f"{r['false']}/{r['known']}",
                    r["unknown"],
                )
                for r in data["resolution"]
            ],
        ),
        "causes": _table(
            ("주입한 원인", "정확히 일치 / 실행"),
            [
                ("단일", f"{cause['single_hits']}/{cause['single_trials']}"),
                ("복합", f"{cause['multi_exact']}/{cause['multi_trials']}"),
            ],
        ),
        "models": _table(
            (
                "Qwen2.5",
                "최초 정답 쌍",
                "정책 검사 후",
                "근거 대조 후",
                "기한 초과 오승인",
                "재질의",
            ),
            [
                (
                    r["model"],
                    *(f"{r[k]}/{r['pairs']}" for k in ("raw", "shadow", "final")),
                    r["unsafe"],
                    r["retries"],
                )
                for r in data["models"]
            ],
        ),
        "retest": _table(
            (
                "정책",
                "최초 일치",
                "적용 전",
                "적용 후",
                "신규 조건 적용 전",
                "신규 조건 적용 후",
            ),
            [
                (
                    r["version"],
                    *(f"{r[k]}/{r['n']}" for k in ("agreed", "before", "after")),
                    *(f"{r[k]}/{r['novel']}" for k in ("novel_before", "novel_after")),
                )
                for r in data["retest"]
            ],
        ),
    }
    return {
        key: f"<!-- results:{key} -->\n{table}\n<!-- /results:{key} -->"
        for key, table in tables.items()
    }


def verify(guide: str, data: dict) -> list[str]:
    return [
        key
        for key, block in blocks(data).items()
        if block not in guide
        or guide.count(f"<!-- results:{key} -->") != 1
        or guide.count(f"<!-- /results:{key} -->") != 1
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", type=Path, metavar="GUIDE")
    mode.add_argument("--json", action="store_true")
    args = parser.parse_args()
    data = measure()
    if args.check:
        invalid = verify(args.check.read_text(encoding="utf-8"), data)
        if invalid:
            parser.exit(1, "Stale or missing results in " + ", ".join(invalid) + "\n")
        print("All measured tables match the supplied guide.")
    elif args.json:
        print(json.dumps(data, sort_keys=True, indent=2, allow_nan=False))
    else:
        print("\n\n".join(blocks(data).values()))


if __name__ == "__main__":
    main()
