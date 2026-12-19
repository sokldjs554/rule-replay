"""Read the same frozen report as the API without injecting faults."""

from rule_replay.experiments.recovery import report

if __name__ == "__main__":
    data = report()
    for entry in data.summaries:
        print(entry.fault, entry.stats)
        print(
            f"p95 근거 · 탐지 {entry.detection_trial}회차 · "
            f"전체 복구 {entry.recovery_trial}회차 · 탐지 후 {entry.after_detection_trial}회차"
        )
