from selective import Point, Sample, build_curve


def test_tied_scores_move_together():
    rows = (
        Sample("A", 0, 10, True),
        Sample("B", 0, 10, False),
        Sample("C", 0, 20, True),
    )
    assert build_curve(rows) == (
        Point(0, 3, 2, 1, 0, 1.0, 2 / 3, 1 / 3),
        Point(11, 1, 1, 0, 2, 1 / 3, 1.0, 2 / 3),
        Point(21, 0, 0, 0, 3, 0.0, None, 1.0),
    )


def test_higher_accuracy_can_hide_more_failures():
    rows = (
        Sample("A", 0, 1, True),
        Sample("B", 0, 2, False),
        Sample("C", 0, 3, True),
        Sample("D", 0, 4, True),
    )
    points = build_curve(rows)
    before, after = points[0], points[2]
    assert after.cutoff == 3
    assert after.answered == 2
    assert before.accuracy < after.accuracy
    assert before.coverage > after.coverage
    assert before.failure_rate < after.failure_rate
