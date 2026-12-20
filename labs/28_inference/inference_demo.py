"""기본 실행은 기존 측정 기록만 읽는다. --score는 직접 작성한 두 함수를 실행한다."""

import argparse

from inference_stats import Hypothesis, holm, zero_event_bound

from rule_replay.experiments.report import Report, recorded_report


def hypotheses(report: Report) -> tuple[Hypothesis, ...]:
    return tuple(Hypothesis(k, report.paired_families[k].p_exact) for k in report.inference.pairs)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--score", action="store_true")
    args = parser.parse_args()
    report = recorded_report()
    plan = report.inference
    rows = hypotheses(report)
    print(f"합성 반품 · {len(plan.families)}개 주문군 · {len(rows)}개 비교 · 배포 근거 제외")
    print(f"분석 조건 {plan.protocol_digest[:12]} / 관측 기록 {report.capture.digest[:12]}")
    for row in rows:
        result = report.paired_families[row.key]
        print(f"{row.key} 개선 {result.improved} 회귀 {result.regressed} 보정 전 p={row.p_exact}")
    if args.score:
        print(f"Holm 보정 · 유의수준 {plan.alpha}")
        for adjusted in holm(rows, plan.alpha):
            print(adjusted)
        print("별도 가정 · 독립 표본에서 위반 0건 · 운영 측정값 아님")
        for n in (0, 100, 298, 299):
            print(zero_event_bound(n))


if __name__ == "__main__":
    main()
