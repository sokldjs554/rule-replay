"""Public fixtures. No reviewer decisions, model access or private files."""

import argparse
from dataclasses import replace
from datetime import date, datetime

from rule_replay.experiments.corroboration_inputs import (
    Source,
    Trace,
    validate_source,
    validate_trace,
)
from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.models import KST

SOURCE = Source(
    binding="a" * 64,
    purchase=datetime(2027, 1, 3, 23, 55, tzinfo=KST),
    receipt=datetime(2027, 1, 4, 0, 5, tzinfo=KST),
    requested=datetime(2027, 1, 5, 0, 5, tzinfo=KST),
    effective_from=date(2026, 12, 1),
    transition="unspecified",
    anchor="purchase",
    unit="calendar_day",
    limit=7,
    inclusive=True,
)
TRACE = Trace(
    SOURCE.binding, WindowFacts(2, 7, "days", True, "confirmed"), "거절", True, "거절", "검토"
)
FRESH = replace(SOURCE, binding="b" * 64, anchor="receipt", unit="elapsed_hour", limit=24)
FRESH_TRACE = replace(
    TRACE, binding=FRESH.binding, facts=WindowFacts(86400, 86400, "seconds", True, "confirmed")
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for name, trace, source in (("일반", TRACE, SOURCE), ("신선", FRESH_TRACE, FRESH)):
        validate_source(source)
        validate_trace(trace)
        print(name, source.anchor, source.unit, trace.facts)
        if args.check:
            from corroboration import propose, rebuild_window

            print(rebuild_window(source))
            print(propose(trace, source))
            print(propose(trace, replace(source, binding="c" * 64)))
            print(propose(trace, None))


if __name__ == "__main__":
    main()
