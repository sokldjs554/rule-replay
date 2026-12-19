"""Read the measured CPU scores without loading either embedding model."""

from selective import Sample

from rule_replay.experiments import margins


def observations() -> dict[str, tuple[Sample, ...]]:
    report = margins.recorded()
    return {arm: margins.samples(report.rows, arm) for arm in report.models}


if __name__ == "__main__":
    report = margins.recorded()
    for arm, points in report.curves.items():
        print(arm, report.models[arm], f"{len(points)}개 기준")
        for point in points:
            print(point)
