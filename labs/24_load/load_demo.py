"""Inspect the API report locally without generating traffic."""

from rule_replay.experiments.load_profile import report

if __name__ == "__main__":
    data = report()
    for stage, profile in zip(data.info.stages, data.profiles, strict=True):
        stats = profile.stats
        print(
            f"동시 {stage.clients:3} · {data.info.seconds}초 내 {stats.completed:,}건 완료 · "
            f"종료 후 {stats.drained:,}건 완료 · 초당 {stats.completed_rps:.3f}건 · "
            f"최대 대기 {stats.peak_waiting}건 · 최대 DB 연결 {stage.db_peak}개"
        )
        print(stats)
