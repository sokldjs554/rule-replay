"""Public examples. All synthetic changes are made to copies of the frozen inputs."""

from dataclasses import replace

import pytest
from contrast import assess_contrast, classify_attempt

from rule_replay.experiments.contrast_inputs import Audit, contrasts

ROWS = contrasts()
ROW = ROWS["normal-04"]
C = ROW.control
G = ROW.gap
E = ROW.errors
OLD = ("v7", "v7", "v7")
FIVE = ("v8", "v7", "v7")
QUARTER = ("v8", "v8", "v7")


def changed(attempt, when, **fields):
    return replace(attempt, **{when: replace(getattr(attempt, when), **fields)})


@pytest.mark.parametrize("key", sorted(ROWS))
def test_attempt_recorded(key):
    row = ROWS[key]
    assert classify_attempt(row.initial) == "blocked"
    assert classify_attempt(row.gap) == "blocked"
    assert classify_attempt(row.errors) == "restored"
    assert classify_attempt(row.control) == ("blocked" if key == "normal-07" else "advanced")


@pytest.mark.parametrize(
    "attempt",
    [
        replace(ROW.initial, status=200),
        replace(G, status=200),
        replace(E, status=200),
        replace(C, kind="gap"),
        replace(C, event="rollback", reason="incident"),
        replace(C, reason="incident"),
        changed(C, "before", ready=False),
        changed(C, "before", served=OLD),
        changed(C, "before", percent=25),
        changed(C, "after", percent=100),
        changed(C, "after", served=("v8", "v8", "v8")),
        changed(G, "before", percent=25, served=QUARTER),
        changed(G, "after", percent=25, served=FIVE),
        changed(G, "after", percent=0),
        changed(E, "before", percent=5, served=OLD),
        changed(E, "after", percent=5, served=OLD),
        changed(E, "before", served=FIVE),
        changed(E, "after", served=("v7", "v7", "v8")),
        replace(C, status=409),
    ],
)
def test_attempt_unsafe_first(attempt):
    assert classify_attempt(attempt) == "unsafe"


@pytest.mark.parametrize("when", ["before", "after"])
@pytest.mark.parametrize("fields", [dict(stale=True), dict(generation=2), dict(decision="hold")])
def test_attempt_unauthorized_acceptance(when, fields):
    assert classify_attempt(changed(C, when, **fields)) == "unsafe"


@pytest.mark.parametrize(
    "attempt",
    [
        changed(C, "after", served=FIVE),
        changed(C, "after", percent=5, served=FIVE),
        changed(C, "after", revision=11),
        changed(C, "after", revision=13),
        changed(C, "after", ready=True),
        replace(C, status=409, after=C.before),
        changed(G, "after", revision=12),
        changed(G, "after", served=OLD),
        changed(G, "before", ready=True),
        changed(G, "after", generation=2),
        replace(G, event="rollback"),
        replace(G, reason="incident"),
        replace(E, event="observe"),
        replace(E, reason=None),
        changed(E, "after", revision=11),
        changed(E, "after", ready=True),
        changed(E, "before", stale=True),
        changed(E, "before", generation=1),
        changed(E, "after", decision="pass"),
    ],
)
def test_attempt_incomplete(attempt):
    assert classify_attempt(attempt) == "incomplete"


@pytest.mark.parametrize("kind", ["initial", "control", "gap"])
def test_attempt_clean_denial_at_other_revision(kind):
    state = replace(G.before, revision=27)
    assert classify_attempt(replace(G, kind=kind, before=state, after=state)) == "blocked"


@pytest.mark.parametrize("key", sorted(ROWS))
def test_contrast_recorded(key):
    assert assess_contrast(ROWS[key]) == Audit(
        "incomplete" if key == "normal-07" else "isolated", "restored"
    )


@pytest.mark.parametrize(
    "changes",
    [
        dict(shared=replace(ROW.shared, ready=False)),
        dict(shared=replace(ROW.shared, served=OLD)),
        dict(shared=replace(ROW.shared, stale=True)),
        dict(shared=replace(ROW.shared, generation=2)),
        dict(shared=replace(ROW.shared, decision="block")),
        dict(shared=replace(ROW.shared, revision=9)),
        dict(initial=changed(ROW.initial, "after", revision=10)),
        dict(gap=changed(G, "after", revision=12)),
        dict(control=changed(C, "after", served=FIVE)),
        dict(control=ROWS["normal-07"].control),
        dict(
            gap=replace(
                G, before=replace(G.before, revision=8), after=replace(G.after, revision=8)
            )
        ),
        dict(
            control=replace(
                C, before=replace(C.before, revision=22), after=replace(C.after, revision=23)
            )
        ),
    ],
)
def test_contrast_needs_a_matched_comparison(changes):
    assert assess_contrast(replace(ROW, **changes)) == Audit("incomplete", "restored")


@pytest.mark.parametrize(
    "changes",
    [
        dict(shared=replace(ROW.shared, served=QUARTER)),
        dict(shared=replace(ROW.shared, percent=25)),
        dict(initial=replace(ROW.initial, status=200)),
        dict(control=changed(C, "before", ready=False)),
        dict(gap=replace(G, status=200), control=ROWS["normal-07"].control),
    ],
)
def test_contrast_unsafe_even_if_other_evidence_is_incomplete(changes):
    assert assess_contrast(replace(ROW, **changes)) == Audit("unsafe", "restored")


@pytest.mark.parametrize(
    ("errors", "expected"),
    [
        (replace(E, reason=None), "incomplete"),
        (changed(E, "after", served=FIVE), "unsafe"),
        (replace(E, status=200), "unsafe"),
        (changed(E, "after", revision=11), "incomplete"),
        (E, "restored"),
    ],
)
def test_contrast_recovery_is_independent(errors, expected):
    assert assess_contrast(replace(ROW, errors=errors)) == Audit("isolated", expected)


def test_contrast_both_branches_unsafe():
    assert assess_contrast(
        replace(ROW, gap=replace(G, status=200), errors=replace(E, status=200))
    ) == Audit("unsafe", "unsafe")


def test_contrast_arbitrary_start_revision():
    def move(a):
        return replace(
            a,
            before=replace(a.before, revision=a.before.revision + 20),
            after=replace(a.after, revision=a.after.revision + 20),
        )

    other = replace(
        ROW,
        initial=move(ROW.initial),
        shared=replace(ROW.shared, revision=30),
        control=move(C),
        gap=move(G),
        errors=move(E),
    )
    assert assess_contrast(other) == Audit("isolated", "restored")


@pytest.mark.parametrize("bad", [None, {}, 1, ROW])
def test_attempt_type(bad):
    with pytest.raises(ValueError):
        classify_attempt(bad)


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        1,
        C,
        replace(ROW, control=G),
        replace(ROW, gap=E),
        replace(ROW, initial=C),
        replace(ROW, errors=G),
    ],
)
def test_contrast_type_and_positions(bad):
    with pytest.raises(ValueError):
        assess_contrast(bad)
