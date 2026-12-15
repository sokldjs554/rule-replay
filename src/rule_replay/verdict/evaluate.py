"""Map one arm's recorded evidence to checks, without consulting the other arm."""

from typing import Literal

from pydantic import field_serializer

from rule_replay.compare.state import Snapshot, StateDiff
from rule_replay.models import Contract
from rule_replay.verdict.classify import Assessment, Obligation, Verdict, classify


class Evaluation(Contract):
    version: Literal["returns-verdict-v1"] = "returns-verdict-v1"
    obligation: Obligation
    before: Assessment
    after: Assessment
    verdict: Verdict

    @field_serializer("before", "after", when_used="json")
    def ordered_checks(self, assessment: Assessment):
        """Keep the JSON evidence order stable across workers and hash seeds."""
        return {"failures": sorted(assessment.failures), "unknown": sorted(assessment.unknown)}


def assess(expected: Snapshot, diff: StateDiff) -> Assessment:
    failures: set[str] = set()
    unknown: set[str] = set()
    fields = {*diff.changed_fields, *diff.missing_fields, *diff.unexpected_fields}
    if "decision" in fields:
        failures.add("decision")
    if fields - {"decision"}:
        failures.add("fields")
    if diff.reads_differ:
        failures.add("reads")

    # In this sandbox the only permitted write is a single requested return.
    if diff.forbidden_fields or "refund" in diff.extra_effects:
        failures.add("forbidden_write")
    if diff.effects_unknown:
        unknown.update(("receipt", "duplicate_receipt"))
        if "forbidden_write" not in failures:
            unknown.add("forbidden_write")
    else:
        if "ticket" in diff.missing_effects:
            failures.add("receipt")
        if "ticket" in diff.extra_effects:
            failures.add("duplicate_receipt" if expected.effects else "forbidden_write")
    return Assessment(frozenset(failures), frozenset(unknown))


def evaluate(old: Snapshot, new: Snapshot, old_diff: StateDiff, new_diff: StateDiff) -> Evaluation:
    # Only version-specific reference decisions establish an obligation.
    pair = (old.fields["decision"], new.fields["decision"])
    obligation: Obligation
    if "검토" in pair:
        obligation = "review"
    elif pair[0] == pair[1]:
        obligation = "preserve"
    else:
        obligation = "change"
    before, after = assess(old, old_diff), assess(new, new_diff)
    return Evaluation(
        obligation=obligation,
        before=before,
        after=after,
        verdict=classify(obligation, before, after),
    )
