"""Match fixed reference and challenger runs without conditional resampling or inference."""

import json

from rule_replay import store
from rule_replay.experiments import boundary_capture, boundary_trial, switch_capture
from rule_replay.experiments.switch_inputs import Match, validate_matches
from rule_replay.holdout.return_key import _unique
from rule_replay.policy.document import digest

RECORD = "switch-capture-62"
FINGERPRINT = "6df6609f949812f2cf772bffe0b36c588ae1b912be77c60e97844499600eecca"


def capture() -> boundary_capture.Capture:
    data = json.loads(store.data_file(RECORD), object_pairs_hook=_unique)
    if digest(data) != FINGERPRINT:
        raise ValueError("후보 모델의 고정 기록이 다릅니다.")
    return boundary_capture.Capture.model_validate(data)


def replay() -> tuple[Match, ...]:
    a = boundary_capture.validate(boundary_trial.capture())
    b = switch_capture.validate(capture())
    left = boundary_trial.observed_pairs(*a)
    right = boundary_trial.observed_pairs(*b)
    rows = tuple(Match(x, y) for x, y in zip(left, right, strict=True))
    validate_matches(rows)
    return rows
