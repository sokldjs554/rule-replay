import json

import pytest
from pydantic import ValidationError

from rule_replay.models import Policy, Scenario
from rule_replay.policy.analysis import compare
from rule_replay.policy.document import parse
from rule_replay.store import data_file

V7 = Policy.model_validate_json(data_file("v7"))
V8 = Policy.model_validate_json(data_file("v8"))
CASES = [Scenario.model_validate(c) for c in json.loads(data_file("cases"))]


def analyze(text):
    return compare(
        parse(V7), parse(V7.model_copy(update={"text": text, "version": "candidate"})), CASES
    )


def test_only_standard_limit_changed():
    result = compare(parse(V7), parse(V8), CASES)
    standard, fresh = result.changes
    assert standard.fields == ["limit"]
    assert (standard.before.limit, standard.after.limit) == (7, 14)
    assert fresh.kind == "unchanged"
    assert fresh.after.quote == V8.text.splitlines()[1]
    assert fresh.after.line == 2
    assert result.metadata_changes == ["effective_from", "transition"]


@pytest.mark.parametrize(
    ("old", "new", "field"),
    [
        ("7일", "3일", "limit"),
        ("구매", "수령", "anchor"),
        ("7일", "7시간", "unit"),
        ("7일 이내", "7일 미만", "inclusive"),
    ],
)
def test_dimension(old, new, field):
    change = analyze(V7.text.replace(old, new)).changes[0]
    assert change.fields == [field]


def test_move_does_not_change_meaning():
    result = analyze("\n".join(reversed(V7.text.splitlines())))
    assert [c.kind for c in result.changes] == ["unchanged", "unchanged"]
    assert all(i.group == "outside" for i in result.impacts)


def test_paraphrase_only():
    result = analyze(V7.text.replace("할 수 있다.", "할 수 있습니다."))
    assert all(c.kind == "wording" for c in result.changes)
    assert not result.review_reasons
    assert all(i.group == "outside" for i in result.impacts)


@pytest.mark.parametrize(
    "raw",
    [
        "  ",
        "[standard] 팝업 규정",
        V7.text + "\n추가 단서",
        V7.text * 2,
        V7.text + "\n" + V7.text,
        V7.text.replace("7일", "0일"),
        V7.text.replace("7일", "7영업일"),
    ],
)
def test_unknown_must_not_silently_pass(raw):
    result = analyze(raw)
    assert result.after.problems
    assert {i.group for i in result.impacts if i.case_id != "S01"} == {"review"}


def test_removed_clause_is_not_a_clean_result():
    result = analyze(V7.text.splitlines()[0])
    assert result.changes[1].kind == "removed"
    assert result.review_reasons


def test_reference_graph():
    result = compare(parse(V7), parse(V8), CASES)
    rows = {i.case_id: i for i in result.impacts}
    assert {k for k, v in rows.items() if v.group == "guard"} == {"F48", "F49", "F72"}
    assert {k for k, v in rows.items() if v.group == "linked"} == {
        "R00",
        "R05",
        "R07",
        "R08",
        "R10",
        "R14",
        "R15",
    }
    assert rows["T01"].group == "review"
    assert rows["S01"].group == "outside"


def test_local_calendar_uses_korea():
    event = next(c for c in CASES if c.id == "T01").model_dump(mode="json")
    event["purchase"] = "2026-11-30T15:00:00Z"
    event["receipt"] = "2026-12-01T03:00:00Z"
    result = compare(parse(V7), parse(V8), [Scenario.model_validate(event)])
    assert result.impacts[0].group == "linked"


@pytest.mark.parametrize("value", ["2026-11-10T00:00:00", "2026-12-31T00:00:00Z"])
def test_bad_clock(value):
    with pytest.raises(ValidationError):
        Scenario.model_validate({**CASES[0].model_dump(), "purchase": value})


def test_unreadable_clause_is_not_deletion():
    result = analyze(V7.text.replace("7일", "7영업일"))
    assert result.changes[0].kind == "unresolved"
    assert result.changes[1].kind == "unchanged"


@pytest.mark.parametrize(
    ("transition", "group"),
    [("existing_orders", "linked"), ("new_orders_only", "guard"), ("unspecified", "review")],
)
def test_policy_transition(transition, group):
    candidate = V8.model_copy(update={"transition": transition})
    diff = compare(parse(V7), parse(candidate), CASES)
    assert next(r for r in diff.impacts if r.case_id == "T01").group == group


def test_equivalent_date_wording_keeps_field_evidence_without_false_impact():
    result = analyze(V7.text.replace("7일 이내", "8일 미만"))
    delta = result.changes[0]
    assert delta.kind == "equivalent"
    assert delta.fields == ["limit", "inclusive"]
    assert delta.window_change.kind == "same"
    assert all(i.group == "outside" for i in result.impacts)


def test_elapsed_time_is_not_rounded_to_whole_hour_for_equivalence():
    result = analyze(V7.text.replace("48시간 이내", "49시간 미만"))
    assert result.changes[1].window_change.kind == "review"
    assert next(i for i in result.impacts if i.case_id == "F49").group == "review"
    assert next(i for i in result.impacts if i.case_id == "R10").group == "guard"


def test_noncomparable_change_requests_targeted_review():
    result = analyze(V7.text.replace("구매 후", "수령 후"))
    assert result.changes[0].window_change.kind == "review"
    assert next(i for i in result.impacts if i.case_id == "R10").group == "review"
    assert next(i for i in result.impacts if i.case_id == "F72").group == "guard"


@pytest.mark.parametrize("anchor, bucket", [("구매", "direct"), ("수령", "boundary")])
def test_selection_uses_clause_anchor_and_local_dates(anchor, bucket):
    case = Scenario.model_validate(
        {
            **next(c for c in CASES if c.id == "R10").model_dump(),
            "purchase": "2026-12-01T14:59:59Z",
            "receipt": "2026-12-01T15:00:00Z",
            "requested": "2026-12-08T15:00:00Z",
        }
    )
    versions = [
        parse(p.model_copy(update={"text": p.text.replace("구매", anchor)})) for p in (V7, V8)
    ]
    result = compare(*versions, [case])
    assert getattr(result.selection, bucket) == ("R10",)


@pytest.mark.parametrize(
    "text",
    [
        V7.text.replace("48시간", "72시간"),
        V7.text.replace("48시간", "72시간").replace("7일", "9일"),
        V7.text.replace("7일", "7영업일"),
        V7.text.replace("구매 후", "수령 후"),
        V7.text,
    ],
)
def test_unsupported_or_metadata_only_keeps_every_related_case(text):
    result = compare(parse(V7), parse(V8.model_copy(update={"text": text})), CASES)
    assert result.selection_note
    selected = result.selection
    assert not (selected.direct or selected.boundary)
    assert selected.guard == tuple(r.case_id for r in result.impacts if r.group == "guard")
    assert set(selected.review + selected.guard) == {c.id for c in CASES if c.intent == "return"}


def test_same_date_window_does_not_create_candidates():
    result = analyze(V7.text.replace("7일 이내", "8일 미만"))
    assert not result.selection_note
    assert not any(result.model_dump()["selection"].values())


def test_selection_keeps_previous_orders_as_controls():
    after = V8.model_copy(update={"transition": "new_orders_only"})
    result = compare(parse(V7), parse(after), CASES)
    assert "T01" in result.selection.guard
    assert not result.selection.review
