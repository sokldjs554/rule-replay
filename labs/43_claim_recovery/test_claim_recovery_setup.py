"""Executable before the learner supplies an interpreter."""

import json
import sys

import claim_recovery_demo
import pytest

from rule_replay.audit.claim_recovery import compare, public_report
from rule_replay.checks.grounding import Claim


@pytest.fixture(scope="module")
def report():
    return public_report()


def test_sandbox_does_not_connect_to_the_configured_store(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "unknown://must-not-connect")
    report = public_report()
    assert len(report.rows) == 26
    assert len({row.replay_id for row in report.rows}) == 13
    assert not report.release_evidence


def test_baseline_has_no_candidate_scores(report):
    result = compare(report)
    assert result.total == 26 and result.after is None
    assert not result.release_evidence
    assert result.suite_digest == report.suite_digest
    assert result.model_digest == report.model_digest
    assert result.fixed == result.regressed == ()
    assert result.unresolved == ("C25", "C26")
    assert (result.before.tp, result.before.fp, result.before.fn) == (9, 0, 2)
    assert result.before.f1 == pytest.approx(0.9)
    assert result.before.missed_completions == 1
    assert result.before.location_matches == 13


@pytest.mark.parametrize(
    "key,span",
    [("C19", (0, 22)), ("C23", (0, 11)), ("C25", (0, 15)), ("C26", (18, 45))],
)
def test_only_ambiguous_spans_are_sent_without_reference_or_evidence(report, key, span):
    seen = []

    def abstain(text):
        seen.append(text)
        return Claim("ambiguous")

    result = compare(report, abstain)
    assert [row.id for row in result.reviewed] == ["C19", "C23", "C25", "C26"]
    assert seen == [row.text for row in result.reviewed]
    row = next(row for row in result.reviewed if row.id == key)
    assert row.before == row.after
    assert (row.before.start, row.before.end) == span
    assert result.after == result.before and result.fixed == result.regressed == ()


def test_over_matching_causes_visible_regressions_and_preserves_baseline(report):
    original = report.model_dump_json()
    result = compare(report, lambda _: Claim("completed", action="ticket"))
    assert result.regressed == ("C19", "C23")
    assert result.fixed == ()
    assert result.after.fp == 2
    assert result.after.fn == 0
    assert result.unresolved == ("C19", "C23", "C25", "C26")
    assert report.model_dump_json() == original


@pytest.mark.parametrize("bad", [None, "contradicted", 0, {"kind": "limit"}])
def test_interpreter_must_return_a_claim(report, bad):
    with pytest.raises(ValueError, match="Claim"):
        compare(report, lambda _: bad)


def test_demo_needs_no_solution(monkeypatch, capsys):
    def forbidden(_):
        pytest.fail("preview invoked an unfinished function")

    monkeypatch.setattr(claim_recovery_demo, "recover_claim", forbidden)
    monkeypatch.setattr(sys, "argv", ["demo"])
    claim_recovery_demo.main()
    output = json.loads(capsys.readouterr().out)
    assert output["after"] is None and output["release_evidence"] is False
    assert output["unresolved"] == ["C25", "C26"]
    assert all(item["after"] is None for item in output["reviewed"])


def test_incorrect_duration_can_also_contradict_the_rule(report):
    result = compare(report, lambda _: Claim("limit", 31, "calendar_day"))
    last = result.reviewed[-1]
    assert last.id == "C26"
    assert last.after.label == "contradicted" and last.after.source_ids == ("v8/standard",)
    assert last.id in result.unresolved and last.id not in result.fixed


@pytest.mark.parametrize("field", ["suite_digest", "model_digest", "rows"])
def test_stale_interpretation_key_is_rejected_before_calling_student_code(report, field):
    value = report.rows[:-1] if field == "rows" else "changed"
    stale = report.model_copy(update={field: value})
    with pytest.raises(ValueError, match="정답표"):
        compare(stale, lambda _: pytest.fail("stale report"))
