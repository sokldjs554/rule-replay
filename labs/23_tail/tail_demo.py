"""Inspect the stored samples locally. No server or model is started."""

from tail_latency import summarize

from rule_replay.experiments.api_timing import recorded

if __name__ == "__main__":
    bundle = recorded()
    print(f"{bundle.info.rounds}회 × {bundle.info.count:,}건 · {len(bundle.samples):,}개 표본")
    print(bundle.samples[0])
    try:
        results = summarize(bundle.samples, rounds=bundle.info.rounds, per_round=bundle.info.count)
    except NotImplementedError as exc:
        print(exc)
    else:
        for result in results:
            print(result)
