"""Public contract examples. Intervention outcomes here are synthetic."""

import pytest
from review import Finding, Review, classify


@pytest.mark.parametrize(
    ("case", "category", "candidate"),
    [
        (Review(None, "block"), "unverified", "not_applicable"),
        (Review("pass", "hold"), "abstained", "not_applicable"),
        (Review("block", "hold"), "abstained", "not_applicable"),
        (Review("pass", "pass"), "correct", "not_applicable"),
        (Review("block", "block", True, True, False), "correct", "not_applicable"),
        (Review("pass", "block"), "false_block", "unknown"),
        (Review("block", "pass"), "missed_violation", "unknown"),
        (Review("pass", "block", True, False, True), "false_block", "retrieval"),
        (Review("block", "pass", False, True, True), "missed_violation", "tool"),
        (Review("pass", "block", False, False, True), "false_block", "joint"),
        (Review("block", "pass", True, True, True), "missed_violation", "ambiguous"),
        (Review("block", "pass", False, False, False), "missed_violation", "unknown"),
        (Review("pass", "block", True, False, False), "false_block", "inconsistent"),
        (Review("pass", "block", True, None, True), "false_block", "unknown"),
        (Review("block", "pass", False, True, None), "missed_violation", "unknown"),
        (Review("block", "pass", None, False, True), "missed_violation", "unknown"),
    ],
)
def test_review(case, category, candidate):
    assert classify(case) == Finding(category, candidate)


def test_missing_reference_precedes_hold():
    # 가설: 평가기가 보류하면 항상 abstained다.
    # 반례: 독립 검토 결과가 없으면 보류 여부보다 정답 부재가 우선한다.
    assert classify(Review(None, "hold")) == Finding("unverified", "not_applicable")


def test_unrun_retrieval_does_not_hide_contradiction():
    # 가설: 검색 단독 실험을 하지 않았다면 원인 후보는 항상 unknown이다.
    # 반례: 도구만 바꾸면 회복됐지만 함께 바꾸면 실패했다는 증거가 이미 있다.
    case = Review("block", "pass", retrieval_fixed=None, tool_fixed=True, joint_fixed=False)
    assert classify(case) == Finding("missed_violation", "inconsistent")
