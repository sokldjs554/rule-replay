import json

import pytest

from rule_replay.models import Policy, Scenario
from rule_replay.policy import semantic
from rule_replay.policy.analysis import compare
from rule_replay.policy.document import parse
from rule_replay.policy.retrieval import Match
from rule_replay.store import data_file

BEFORE, AFTER = [parse(Policy.model_validate_json(data_file(v))) for v in ("v7", "v8")]
CASES = [Scenario.model_validate(c) for c in json.loads(data_file("cases"))]


def test_workspace_merges_evidence_in_original_order(client):
    ws = client.get("/v1/workspace").json()
    retrieval = ws["comparison"]["retrieval"]
    assert retrieval["semantic_status"] == "ready"
    matches = retrieval["matches"]
    assert [m["case_id"] for m in matches] == [c.id for c in CASES if c.intent == "return"]
    evidence = {m["case_id"]: m["reasons"] for m in matches}
    assert evidence["F49"] == ["keyword", "semantic", "required"]
    assert evidence["F48"] == ["required"]
    assert evidence["R05"] == ["clause", "keyword"]
    assert evidence["R07"] == ["clause", "keyword", "semantic", "required"]
    assert "R05" not in ws["comparison"]["selection"]["direct"]


def test_guard_survives_without_any_search_hit():
    original = next(c for c in CASES if c.id == "F49")
    changed = original.model_copy(
        update={"id": "fresh-edge", "references": [], "question": "이틀 지났어요."}
    )
    result = compare(BEFORE, AFTER, [changed])
    assert result.retrieval.semantic_status == "unavailable"
    assert result.selection.guard == ("fresh-edge",)
    assert result.retrieval.matches == (Match("fresh-edge", ("required",)),)


def test_question_edit_invalidates_scores_and_preserves_controls():
    edited = [CASES[0].model_copy(update={"question": "문장 변경"}), *CASES[1:]]
    result = compare(BEFORE, AFTER, edited)
    assert result.retrieval.semantic_status == "unavailable"
    assert all("semantic" not in m.reasons for m in result.retrieval.matches)
    assert result.selection == compare(BEFORE, AFTER, CASES).selection


@pytest.mark.parametrize("bad_index", [None, {}, {"scores": {"general": {"X": 0.8}}}])
def test_missing_or_corrupt_scores_do_not_claim_a_model_result(monkeypatch, bad_index):
    index = semantic.load_index()
    monkeypatch.setattr(
        semantic,
        "load_index",
        lambda: None if bad_index is None else {**index, **(bad_index or {"digest": "broken"})},
    )
    result = compare(BEFORE, AFTER, CASES)
    assert result.retrieval.semantic_status == "unavailable"
    assert all("semantic" not in m.reasons for m in result.retrieval.matches)
    assert "F49" in {m.case_id for m in result.retrieval.matches}


def test_no_change_does_not_search():
    result = compare(BEFORE, BEFORE, CASES)
    assert result.retrieval.semantic_status == "not_applicable"
    assert not result.retrieval.matches


def test_semantic_cache_keys_follow_subject_and_not_row_order():
    general = semantic.semantic_hits(CASES, {"general"})
    fresh = semantic.semantic_hits(CASES, {"fresh"})
    assert general != fresh
    assert len(general) == len(fresh) == semantic.TOP_K
    assert semantic.semantic_hits(CASES[::-1], {"fresh"}) == fresh
    assert set(semantic.semantic_hits(CASES, {"fresh", "general"})) == set(general + fresh)


def test_preview_uses_new_subject_and_keeps_unrelated_controls(client):
    after = BEFORE.policy.model_copy(
        update={"version": "new", "text": BEFORE.policy.text.replace("48시간", "72시간")}
    )
    data = client.post(
        "/v1/policy-diffs",
        json={
            "before": BEFORE.policy.model_dump(mode="json"),
            "after": after.model_dump(mode="json"),
        },
    ).json()
    sources = {m["case_id"]: m["reasons"] for m in data["retrieval"]["matches"]}
    assert {key for key, why in sources.items() if "semantic" in why} == set(
        semantic.semantic_hits(CASES, {"fresh"})
    )
    assert "clause" in sources["F49"]
    assert "clause" not in sources["R10"]
    assert "required" in sources["R10"]
    assert "oracle" not in data
