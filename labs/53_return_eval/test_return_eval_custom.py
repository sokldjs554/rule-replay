"""전체 정확도에 드러나지 않는 회귀와 판본별 미응답을 검사한다."""

from return_eval import evaluate_round

from rule_replay.experiments.return_inputs import Metrics, Row, wilson


def test_equal_accuracy_can_hide_regression():
    rows = (
        Row("Desk74", "v7", "general_15_plus", "거절", "거절", "거절"),
        Row("Desk74", "v8", "general_15_plus", "거절", "검토", "거절"),
        Row("Pen86", "v7", "general_0_7", "승인", "승인", "승인"),
        Row("Pen86", "v8", "general_0_7", "승인", "승인", "검토"),
    )
    report = evaluate_round(rows)
    assert report.v8 == Metrics(2, 1, 1, 1, 1, 0, 0, 0, 1, 0, 0.0, 1.0, wilson(1, 2), wilson(1, 2))
    assert report.v7.regressed == 0
    assert report.decision == "block"
    assert report.release_evidence is False


def test_missing_and_review_across_versions():
    rows = (
        Row("Pear62", "v7", "fresh_to_48h", "승인", "승인", "승인"),
        Row("Pear62", "v8", "fresh_to_48h", "승인", None, None),
        Row("Rug91", "v7", "transition", "거절", "검토", "거절"),
        Row("Rug91", "v8", "transition", "검토", "검토", "검토"),
    )
    report = evaluate_round(rows)
    assert report == evaluate_round(rows[::-1])
    assert report.v7 == Metrics(2, 1, 2, 1, 0, 0, 0, 0, 0, 0, 0.5, 1.0, wilson(1, 2), wilson(2, 2))
    assert report.v8 == Metrics(2, 1, 1, 0, 0, 0, 0, 0, 0, 1, 0.0, 1.0, wilson(1, 2), wilson(1, 2))
    assert tuple(s.group for s in report.segments) == ("transition", "fresh_to_48h")
    transition, fresh = report.segments
    assert transition.v8.after_correct == 1
    assert transition.v8.missing == 0
    assert fresh.v8.missing == 1
    assert fresh.v8.unresolved == 0
    assert report.decision == "hold"
    assert report.release_evidence is False
