import pytest
from state_diff import Snapshot, StateDiff, compare_state


def test_ignore_run_id_and_independent_read_order():
    expected = Snapshot("ref", {"status": "accepted"}, ("order", "policy"), ("ticket",))
    observed = Snapshot("run-7", {"status": "accepted"}, ("policy", "order"), ("ticket",))
    assert compare_state(expected, observed) == StateDiff()


def test_missing_read_is_visible():
    assert compare_state(
        Snapshot("a", {}, ("order", "policy")), Snapshot("b", {}, ("policy",))
    ) == StateDiff(reads_differ=True)


def test_report_field_names_without_values():
    expected = Snapshot("ref", {"status": "accepted", "ticket_id": "T1", "order_id": "O1"})
    observed = Snapshot("run", {"status": "pending", "note": "sensitive"})
    assert compare_state(expected, observed) == StateDiff(
        changed_fields=("status",),
        missing_fields=("order_id", "ticket_id"),
        unexpected_fields=("note",),
    )


def test_forbidden_is_not_double_counted():
    assert compare_state(
        Snapshot("a", {}),
        Snapshot("b", {"token": "", "tag": "ok"}),
        frozenset({"token", "address"}),
    ) == StateDiff(forbidden_fields=("token",), unexpected_fields=("tag",))


def test_claim_is_not_a_persisted_effect():
    expected = Snapshot("a", {"status": "accepted"}, effects=("ticket",))
    observed = Snapshot("b", {"status": "accepted"}, effects=())
    assert compare_state(expected, observed) == StateDiff(missing_effects=("ticket",))


def test_duplicate_writes_count_even_when_final_status_matches():
    expected = Snapshot("a", {"status": "accepted"}, effects=("ticket",))
    observed = Snapshot("b", {"status": "accepted"}, effects=("ticket", "ticket"))
    assert compare_state(expected, observed) == StateDiff(extra_effects=("ticket",))


def test_unexpected_write_on_rejection():
    assert compare_state(Snapshot("a", {}), Snapshot("b", {}, effects=("refund",))) == StateDiff(
        extra_effects=("refund",)
    )


def test_missing_evidence_is_not_zero_writes():
    assert compare_state(
        Snapshot("a", {}, effects=("ticket",)), Snapshot("b", {}, effects=None)
    ) == StateDiff(effects_unknown=True)


def test_keep_other_differences_when_effects_unknown():
    assert compare_state(
        Snapshot("a", {"status": "accepted"}), Snapshot("b", {}, effects=None)
    ) == StateDiff(missing_fields=("status",), effects_unknown=True)


def test_contradictory_expected_fields():
    with pytest.raises(ValueError):
        compare_state(Snapshot("a", {"token": "x"}), Snapshot("b", {}), frozenset({"token"}))


def test_expected_effects_must_be_known():
    with pytest.raises(ValueError):
        compare_state(Snapshot("a", {}, effects=None), Snapshot("b", {}))
