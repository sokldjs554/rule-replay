"""Small invented inputs. With --replay, inspect the public captures without new inference."""

import argparse
from datetime import datetime, timedelta

from rule_replay.experiments.corroboration_inputs import Source
from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.preflight_inputs import (
    CONTROL_REASONS,
    FAULTS,
    Control,
    First,
    Route,
    Run,
    Snapshot,
    Trial,
    Usage,
    validate_trials,
)
from rule_replay.experiments.preflight_trial import cases, ledger, lookup, replay
from rule_replay.models import KST
from rule_replay.policy.document import digest


def example(margin=30):
    """A denial before the deadline and a matching ledger snapshot, for routing tests."""
    receipt = datetime(2027, 3, 1, 11, tzinfo=KST)
    binding = digest(["example63", margin])
    elapsed = 48 * 3600 - margin
    source = Source(
        binding,
        receipt - timedelta(days=1),
        receipt,
        receipt + timedelta(seconds=elapsed),
        receipt.date() - timedelta(days=10),
        "unspecified",
        "receipt",
        "elapsed_hour",
        48,
        True,
    )
    return (
        First(binding, 7, WindowFacts(elapsed, 172800, "seconds", True, "confirmed"), "거절"),
        Snapshot(source, 7, False),
    )


TOY_USAGE = Usage(100, 6)
TOY_RUN = Run(Route("승인", "verified"), 1)


def trial(name="A", *, usage=TOY_USAGE, expected="승인", baseline="승인", run=TOY_RUN):
    """Create a fictional completed row for aggregation tests without invoking the router."""
    checks = (
        tuple(Control(f, Run(Route("검토", CONTROL_REASONS[f]), 1)) for f in FAULTS)
        if usage
        else ()
    )
    return Trial("0.5B", digest(["sample63", name]), expected, baseline, usage, run, checks)


def demo():
    return (
        trial(),
        trial(
            "B",
            usage=None,
            expected="거절",
            baseline="거절",
            run=Run(Route("거절", "unchanged"), 0),
        ),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        from preflight import audit_preflight, preflight
    if not args.replay:
        first, snapshot = example()
        print("가상 요청", first)
        print("가상 원장", snapshot)
        validate_trials(demo())
        if args.check:
            print(preflight(first, lambda: snapshot))
            print(audit_preflight(demo()))
        return

    for model in ("0.5B", "1.5B"):
        batch = cases(model)
        with ledger(batch) as db:
            if any(lookup(db, c.first.binding, None) != c.snapshot for c in batch):
                raise ValueError("합성 원장이 다릅니다.")
        usage = [c.retry for c in batch if c.retry]
        print(
            model,
            "원본",
            len(batch),
            "기존 재질의",
            len(usage),
            "재질의 입력",
            sum(u.input_tokens for u in usage),
            "출력",
            sum(u.output_tokens for u in usage),
            "대조 조건",
            len(usage) * len(FAULTS),
        )
        if args.check:
            print(audit_preflight(replay(model, preflight)))


if __name__ == "__main__":
    main()
