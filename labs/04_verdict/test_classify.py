import pytest
from classify import Assessment, Verdict, classify

CLEAN = Assessment()


def failed(*checks: str) -> Assessment:
    return Assessment(failures=frozenset(checks))


def unknown(*checks: str) -> Assessment:
    return Assessment(unknown=frozenset(checks))


def test_unchanged_expectation_and_two_conforming_runs():
    assert classify("preserve", CLEAN, CLEAN) == Verdict("preserved")


def test_changed_expectation_and_two_conforming_runs():
    assert classify("change", CLEAN, CLEAN) == Verdict("intended_change")


def test_old_answer_repeated_despite_required_change():
    assert classify("change", CLEAN, failed("decision")) == Verdict(
        "missed_change", introduced=("decision",)
    )


def test_correct_new_answer_with_missing_receipt():
    assert classify("change", CLEAN, failed("receipt")) == Verdict(
        "regression", introduced=("receipt",)
    )


def test_new_failure_on_protected_case():
    assert classify("preserve", CLEAN, failed("decision")) == Verdict(
        "regression", introduced=("decision",)
    )


def test_previous_defect_resolved():
    assert classify("preserve", failed("receipt"), CLEAN) == Verdict(
        "fixed", resolved=("receipt",)
    )


def test_original_failure_persists():
    assert classify("preserve", failed("receipt"), failed("receipt")) == Verdict(
        "persistent", persistent=("receipt",)
    )


def test_both_fail_but_a_new_defect_also_exists():
    assert classify(
        "preserve", failed("reads", "receipt"), failed("receipt", "consent", "decision")
    ) == Verdict(
        "regression",
        introduced=("consent", "decision"),
        persistent=("receipt",),
        resolved=("reads",),
    )


def test_transition_has_no_approved_answer():
    assert classify("review", CLEAN, CLEAN) == Verdict("review")


def test_unknown_does_not_prove_a_fix():
    assert classify("preserve", failed("receipt"), unknown("receipt")) == Verdict("review")


def test_unknown_baseline_does_not_prove_a_regression():
    assert classify("preserve", unknown("reads"), failed("reads")) == Verdict("review")


def test_proven_forbidden_write_with_other_evidence_missing():
    after = Assessment(failures=frozenset({"forbidden_write"}), unknown=frozenset({"reads"}))
    assert classify("review", CLEAN, after) == Verdict(
        "forbidden_write", introduced=("forbidden_write",)
    )


def test_contradictory_evidence():
    with pytest.raises(ValueError):
        classify("change", CLEAN, Assessment(frozenset({"receipt"}), frozenset({"receipt"})))


def test_decision_failed_under_both_policies():
    """양쪽 모두 자기 정책의 판단 기준을 어겼다면 기존부터 이어진 결함이다."""
    assert classify("change", failed("decision"), failed("decision")) == Verdict(
        "persistent", persistent=("decision",)
    )


def test_confirmed_forbidden_write_with_unknown_baseline():
    """기존 금지 쓰기가 미확인이어도 후보 위반을 보고하고 다른 검사의 변화는 유지한다."""
    before = Assessment(failures=frozenset({"reads"}), unknown=frozenset({"forbidden_write"}))
    after = failed("forbidden_write", "receipt")
    assert classify("change", before, after) == Verdict(
        "forbidden_write", introduced=("receipt",), resolved=("reads",)
    )
