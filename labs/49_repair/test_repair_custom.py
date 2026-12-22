from dataclasses import replace

from repair import assess_repair, summarize_repairs

from rule_replay.experiments.policy_pairs import PolicyPair
from rule_replay.experiments.repair_inputs import Effect, RepairSummary, Trial


def test_recovery_and_v7_loss_in_same_order():
    before = PolicyPair("desk-73", "거절", "승인", "거절", "검토")
    after = replace(before, old="승인", new="승인")
    loss = Trial(before, after)
    assert assess_repair(loss) == Effect("recovered", False, False, ("v7",), ())
    assert summarize_repairs((loss,)) == RepairSummary(
        1, ("desk-73",), 1.0, (), (), ("desk-73",), (), "block"
    )

    missing = Trial(before, replace(after, old=None))
    assert assess_repair(missing) == Effect("recovered", False, False, (), ("v7",))
    assert summarize_repairs((missing,)) == RepairSummary(
        1, ("desk-73",), 1.0, (), (), (), ("desk-73",), "hold"
    )


def test_unknown_origin_and_persistent_false_approval():
    prior = PolicyPair("lamp-62", "거절", "검토", "거절", None)
    unknown = Trial(prior, replace(prior, new="승인"))
    denied = PolicyPair("tea-84", "거절", "거절", "거절", "승인")
    persistent = Trial(denied, denied)

    assert assess_repair(unknown) == Effect("not_eligible", True, None, (), ("v8",))
    assert assess_repair(persistent) == Effect("not_eligible", True, False, (), ())
    assert summarize_repairs((persistent, unknown)) == RepairSummary(
        0, (), None, ("lamp-62", "tea-84"), (), (), ("lamp-62",), "block"
    )
