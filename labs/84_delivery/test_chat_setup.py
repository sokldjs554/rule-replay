from chat_delivery import assess
from chat_inputs import SAMPLE, Delivery, Observation


def test_scaffold_loads_without_sendbird():
    assert callable(assess)
    assert len(SAMPLE) == 3 and all(isinstance(r, Observation) for r in SAMPLE)
    assert Delivery("confirmed", 1, 1, 1).repeated == 1
