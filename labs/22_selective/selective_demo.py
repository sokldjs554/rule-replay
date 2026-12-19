"""Read the measured CPU scores without loading either embedding model."""

from selective import Sample, build_curve

from rule_replay.experiments import margins


def observations() -> dict[str, tuple[Sample, ...]]:
    report = margins.recorded()
    return {
        arm: tuple(
            Sample(row.case_id, row.repeat, row.margin, row.correct)
            for row in report.rows
            if row.arm == arm
        )
        for arm in report.models
    }


if __name__ == "__main__":
    inputs = observations()
    for arm, rows in inputs.items():
        print(arm, len(rows), rows[0])
    try:
        for arm, rows in inputs.items():
            points = build_curve(rows)
            print(arm, len(points), "개 기준")
            for point in points:
                print(point)
    except NotImplementedError as exc:
        print(exc)
