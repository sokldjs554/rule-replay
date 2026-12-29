from alert_inputs import EXAMPLES, Failure, Plan
from alert_policy import decide


def test_lab_interfaces():
    assert callable(decide)
    assert len(set(EXAMPLES)) == 6
    assert all(type(row) is Failure for row in EXAMPLES)
    assert Plan("review").delay is None
