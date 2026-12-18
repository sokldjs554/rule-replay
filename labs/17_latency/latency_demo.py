"""Read only the recorded CPU timings, without loading a model."""

from latency import compare_latency

from rule_replay.experiments.report import model_timings, recorded_report


def observations():
    report = recorded_report()
    cases = tuple(case.id for case in report.cases)
    return cases, model_timings(report.capture), report.repeats


def main():
    cases, rows, repeats = observations()
    print(f"CPU 검색 기록 · {len(cases)}건 × {repeats}회 × 2개 모델 · {len(rows)}행")
    print(rows[0])
    print(compare_latency(cases, rows, repeats))


if __name__ == "__main__":
    main()
