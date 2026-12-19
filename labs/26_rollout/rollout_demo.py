"""Read the stored experiment. Never start a release or change a route."""

from rollout_stats import SCENARIOS, assess, summarize

from rule_replay.experiments.rollout import report

if __name__ == "__main__":
    data = report().capture
    rows = tuple(t.observation() for t in data.rows)
    for scenario in SCENARIOS:
        group = [r for r in rows if r.scenario == scenario]
        print(f"{scenario} · {len(group)}회 · 1회차 최종 응답 {group[0].routes[-1].served}")
    print("첫 번째 입력", rows[0])
    try:
        for r in rows:
            verdict = assess(r)
            if verdict != "pass":
                print(r.scenario, r.number, verdict)
        print(summarize(rows))
    except NotImplementedError as exc:
        print(exc)
