"""Inspect the stored samples locally. No server or model is started."""

from rule_replay.experiments.api_timing import recorded, report

if __name__ == "__main__":
    bundle = recorded()
    print(f"{bundle.info.rounds}회 × {bundle.info.count:,}건 · {len(bundle.samples):,}개 표본")
    print(bundle.samples[0])
    for result in report().round_stats:
        print(result)
