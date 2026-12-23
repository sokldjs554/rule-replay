"""공개 가상 주문 두 건을 사용한다. 기본 실행은 입력만 표시한다."""

import argparse

from retry_policy import audit_retries, reconsider

from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.retry_inputs import Request, replay

EARLY = WindowFacts(3, 7, "days", True, "confirmed")
LATER = WindowFacts(3, 14, "days", True, "confirmed")
LATE = WindowFacts(86401, 86400, "seconds", True, "confirmed")
UNKNOWN = WindowFacts(1, 14, "days", True, "uncertain")
REQUESTS = (
    Request("DemoA", "v7", EARLY, "거절", "승인", 21, 6),
    Request("DemoA", "v8", LATER, "승인", "거절", 25, 6),
    Request("DemoB", "v7", LATE, "거절", "승인", 22, 6),
    Request("DemoB", "v8", UNKNOWN, "거절", "승인", 26, 6),
)


def demo_key():
    return {
        ("DemoA", "v7"): "승인",
        ("DemoA", "v8"): "승인",
        ("DemoB", "v7"): "거절",
        ("DemoB", "v8"): "검토",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if not args.check:
        for row in REQUESTS:
            print(row)
        return
    result = replay(REQUESTS, reconsider, demo_key)
    for row in result.rows:
        print(row.order_id, row.version, row.baseline.outcome, "→", row.shadow, "호출", row.called)
    print("추가 토큰", result.extra_input_tokens, result.extra_output_tokens)
    print(audit_retries(result.rows))


if __name__ == "__main__":
    main()
