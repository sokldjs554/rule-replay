"""Read only the recorded CPU timings, without loading a model."""

from latency import Timing, compare_latency

from rule_replay.experiments.report import recorded_report


def observations():
    report = recorded_report()
    cases = tuple(case.id for case in report.cases)
    rows = tuple(
        Timing(obs.case_id, obs.repeat, obs.arm, obs.latency_us)
        for obs in report.capture.observations
        if obs.arm in ("B", "E")
    )
    return cases, rows, report.repeats


def main():
    cases, rows, repeats = observations()
    print(f"CPU 검색 기록 · {len(cases)}건 × {repeats}회 × 2개 모델 · {len(rows)}행")
    print(rows[0])
    try:
        print(compare_latency(cases, rows, repeats))
    except NotImplementedError as exc:
        print(exc)


if __name__ == "__main__":
    main()
