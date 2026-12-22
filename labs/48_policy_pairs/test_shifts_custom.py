from dataclasses import replace

from shifts import classify_shift, compare_models

from rule_replay.experiments.policy_pairs import Comparison, PolicyPair, Shift


def test_incomplete_old_and_known_unsafe_new():
    baseline = PolicyPair("lamp-72", "거절", "검토", "거절", "검토")
    candidate = replace(baseline, old=None, new="승인")
    assert classify_shift(candidate) == Shift("review", "incomplete", True)
    assert compare_models((baseline,), (candidate,)) == Comparison(
        0, (), (), ("lamp-72",), None, ("lamp-72",), (), ()
    )

    missing = replace(candidate, new=None)
    assert classify_shift(missing) == Shift("review", "incomplete", None)
    assert compare_models((baseline,), (missing,)) == Comparison(
        0, (), (), ("lamp-72",), None, (), (), ("lamp-72",)
    )


def test_net_zero_with_different_risks():
    fresh = PolicyPair("fresh-54", "거절", "거절", "거절", "승인")
    lamp = PolicyPair("lamp-91", "승인", "검토", "승인", "검토")
    candidate = (replace(lamp, new="승인"), replace(fresh, new="거절"))
    assert compare_models((fresh, lamp), candidate) == Comparison(
        2, ("fresh-54",), ("lamp-91",), (), 0.0, ("lamp-91",), ("fresh-54",), ()
    )
