from dataclasses import replace

from followup import classify_window, plan_followup

from rule_replay.experiments.followup_inputs import Arm, Plan, Reading, Study


def test_unequal_traffic_at_both_boundaries():
    # 기준 3/75 = 4%, 후보 9/150 = 6%. 지연도 정확히 1.5배다.
    base = Arm(75, 3, 1234)
    candidate = Arm(150, 9, 1851)
    assert classify_window(Reading(1, base, candidate)) == "steady"
    assert classify_window(Reading(1, base, replace(candidate, errors=10))) == "errors"
    assert classify_window(Reading(1, base, replace(candidate, p95_ns=1852))) == "latency"
    assert classify_window(Reading(1, base, Arm(150, 10, 1852))) == "both"


def test_gap_resets_progress_and_cannot_erase_rollback():
    base = Arm(250, 0, 800)
    steady = Arm(57, 0, 980)
    history = tuple(Reading(i, base, steady) for i in range(1, 6)) + (
        Reading(6, base, Arm(53, 0, 1201)),
    )
    extra = (Reading(7, base, None), Reading(8, base, Arm(37, 1, 990)))
    study = Study("normal", history, extra, budget=4)
    assert plan_followup(study) == Plan("observe", "errors", 8, 1, 37)

    extended = extra + (Reading(9, base, Arm(46, 0, 1300)), Reading(10, base, steady))
    assert plan_followup(replace(study, extra=extended)) == Plan("rollback", "latency", 9, 2, 83)
