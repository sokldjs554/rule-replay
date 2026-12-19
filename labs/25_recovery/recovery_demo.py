"""Inspect a frozen experiment locally without running the fault injector."""

from recovery_stats import summarize

from rule_replay.experiments.recovery import FAULTS, report

if __name__ == "__main__":
    data = report().capture
    groups = [tuple(r for r in data.rows if r.fault == fault) for fault in FAULTS]
    for rows in groups:
        print(f"{rows[0].fault} · {len(rows)}회 · 첫 번째 관측")
        print(rows[0].model_dump(exclude={"job", "operation"}))
    try:
        for rows in groups:
            print(rows[0].fault, summarize(rows))
    except NotImplementedError as exc:
        print(exc)
