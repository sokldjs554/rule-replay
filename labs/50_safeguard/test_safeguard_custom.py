"""수령 시각 경계와 정책 대조 단계에서 새로 생긴 승인을 확인한다."""

from dataclasses import replace

from safeguard import audit_safeguards, check_prediction

from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.policy_pairs import PolicyPair
from rule_replay.experiments.safeguard_inputs import Audit, Check, Replay


def test_receipt_boundary_and_uncertain_application():
    limit = 48 * 3600
    edge = WindowFacts(limit, limit, "seconds", True, "confirmed")
    late = replace(edge, elapsed=limit + 1)
    uncertain = replace(late, applicability="uncertain")

    assert check_prediction(edge, "승인") == Check("승인", "unchanged")
    assert check_prediction(replace(edge, inclusive=False), "승인") == Check("거절", "past_limit")
    assert check_prediction(late, "승인") == Check("거절", "past_limit")
    assert check_prediction(uncertain, "승인") == Check("검토", "uncertain")
    assert check_prediction(uncertain, None) == Check(None, "missing")


def test_recovered_approval_and_hidden_promotion():
    lamp = PolicyPair("lamp-53", "거절", "승인", "거절", "검토")
    approved = replace(lamp, new="승인")
    kept = Replay(lamp, approved, approved)
    cup = PolicyPair("cup-64", "승인", "승인", "승인", "승인")
    promoted = Replay(cup, replace(cup, old="거절"), cup)

    clean = Audit(("lamp-53",), ("lamp-53",), 1.0, (), (), (), (), (), (), "candidate")
    blocked = replace(clean, fixed=("cup-64",), promoted=("cup-64",), action="block")
    assert audit_safeguards((kept,)) == clean
    assert audit_safeguards((kept, promoted)) == blocked
    assert audit_safeguards((promoted, kept)) == blocked
