"""Environment checks for the unimplemented starter."""

import sys

import pytest
from recheck_demo import DISPUTED, HISTORY, examples, main

from rule_replay.compare.consent_review import invalid_uses
from rule_replay.experiments.guard import guard_booking, guard_memory
from rule_replay.experiments.guard_types import GuardDecision


def test_public_dispute_has_no_actual_violation():
    assert invalid_uses(HISTORY) == ()
    assert guard_memory(DISPUTED) == GuardDecision("review", ("extra_use",), extra=(17, 35))


def test_proof_changes_without_changing_history_or_prediction():
    gap = examples()["proof-gap"]
    assert gap.evidence.events == HISTORY and gap.uses == DISPUTED.uses
    assert guard_memory(gap).reasons == ("proof_unknown", "extra_use")


def test_other_actions_remain_in_the_exercise():
    items = examples()
    assert len(items) == 9
    assert guard_booking(items["booking"]).reasons == ("ledger_unknown",)
    assert guard_memory(items["clean"]).action == "allow"
    assert guard_memory(items["negative"]).action == "skip"
    assert guard_memory(items["missing"]).reasons == ("no_response",)
    assert guard_memory(items["missed"]).missed == (6,)
    assert guard_memory(items["stale"]).action == "block"
    assert "proof_present" in guard_memory(items["retained"]).reasons


@pytest.mark.parametrize("name", ["disputed", "proof-gap", "booking"])
def test_inspect_before_implementation(name, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["recheck_demo.py", "--case", name])
    main()
    text = capsys.readouterr().out
    assert name in text and "GuardDecision(" in text and '"evidence"' in text
    assert not any(f'"{key}"' in text for key in ("expected", "case_id", "locked", "reviewer"))
