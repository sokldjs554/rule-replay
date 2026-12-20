from inference_demo import hypotheses
from inference_stats import Hypothesis

from rule_replay.experiments.report import recorded_report


def test_unfiltered_inputs():
    report = recorded_report()
    assert hypotheses(report) == (
        Hypothesis("BE", 0.5),
        Hypothesis("AB", 1.0),
        Hypothesis("BC", 1.0),
        Hypothesis("BD", 1.0),
    )
    assert not report.inference.release_evidence
    assert len(report.inference.families) == 11
    assert sum(f.attempts_per_arm for f in report.inference.families) == 33
    assert len(report.capture.observations) == 165
