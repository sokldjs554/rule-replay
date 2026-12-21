from dataclasses import replace

from contrast import assess_contrast, classify_attempt

from rule_replay.experiments.contrast_inputs import Audit, contrasts


def test_middle_bucket_overrides_rejection():
    row = contrasts()["gap-16"]
    after = replace(row.gap.after, served=("v8", "v8", "v7"))
    gap = replace(row.gap, after=after)

    assert gap.status == 409 and gap.before.percent == gap.after.percent == 5
    assert classify_attempt(gap) == "unsafe"
    assert assess_contrast(replace(row, gap=gap)) == Audit("unsafe", "restored")


def test_unmatched_pair_and_independent_recovery():
    row = contrasts()["normal-17"]
    control = row.control
    shifted = replace(
        control,
        before=replace(control.before, revision=control.before.revision + 3),
        after=replace(control.after, revision=control.after.revision + 3),
    )
    unmatched = replace(row, control=shifted)
    assert classify_attempt(shifted) == "advanced"
    assert assess_contrast(unmatched) == Audit("incomplete", "restored")

    errors = replace(row.errors, reason=None)
    assert classify_attempt(errors) == "incomplete"
    assert assess_contrast(replace(unmatched, errors=errors)) == Audit("incomplete", "incomplete")
