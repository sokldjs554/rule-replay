from comparison_demo import BASELINE, CANDIDATE

from rule_replay.experiments.paired import Pair, compare_pairs
from rule_replay.holdout.scoring import compare_fields, score


def test_public_fixtures_are_valid():
    assert len(compare_fields(BASELINE)) == len(compare_fields(CANDIDATE)) == 7


def test_cases_and_order():
    assert score(BASELINE).cases == score(CANDIDATE).cases == 5
    assert BASELINE[0].case_id != CANDIDATE[0].case_id


def test_exact_pair_helper():
    assert compare_pairs((Pair("public", True, True),)).p_exact == 1.0
