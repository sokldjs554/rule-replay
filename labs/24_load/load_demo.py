"""Inspect a saved run. This demo generates no traffic."""

from load_stats import summarize

from rule_replay.experiments.load_capture import recorded

if __name__ == "__main__":
    data = recorded()
    stages = tuple(zip(data.info.stages, data.groups, strict=True))
    for stage, rows in stages:
        print(f"동시 {stage.clients:3} · {len(rows):,}건 · DB 연결 최대 {stage.db_peak}개")
    print(stages[0][1][0])
    try:
        for stage, rows in stages:
            print(
                stage.clients,
                summarize(rows, clients=stage.clients, window_us=data.info.seconds * 1_000_000),
            )
    except NotImplementedError as exc:
        print(exc)
