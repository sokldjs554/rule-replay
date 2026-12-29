"""공개 계약 테스트. decide 구현 후 실습 디렉터리 전체를 실행한다."""

import pytest
from alert_inputs import Failure, Plan
from alert_policy import decide


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (Failure(1, 429), Plan("retry", 2)),
        (Failure(2, 503, 0), Plan("retry", 4)),
        (Failure(3, 429, 4), Plan("retry", 8)),
        (Failure(2, 429, 19), Plan("retry", 19)),
        (Failure(3, 503, 51), Plan("retry", 51)),
        (Failure(1, 503, 120), Plan("stop")),
        (Failure(4, 503), Plan("stop")),
        (Failure(4, 429, 1), Plan("stop")),
        (Failure(1, None), Plan("review")),
        (Failure(4, 200), Plan("review")),
        (Failure(2, 204), Plan("review")),
        (Failure(2, 299, 90), Plan("review")),
        (Failure(1, 100), Plan("stop")),
        (Failure(2, 302, 12), Plan("stop")),
        (Failure(1, 403), Plan("stop")),
        (Failure(3, 408), Plan("stop")),
        (Failure(2, 500), Plan("stop")),
        (Failure(2, 502), Plan("stop")),
        (Failure(4, 599), Plan("stop")),
    ],
)
def test_policy(failure, expected):
    assert decide(failure) == expected


@pytest.mark.parametrize(
    "failure",
    [
        None,
        {},
        (1, 429, None),
        Failure(0, 429),
        Failure(5, 429),
        Failure(True, 429),
        Failure(1.0, 503),
        Failure(1, False),
        Failure(1, 99),
        Failure(4, 600),
        Failure(1, "429"),
        Failure(1, 200.0),
        Failure(4, 400, -1),
        Failure(1, None, 0),
        Failure(1, 429, True),
        Failure(2, 503, 2.5),
        Failure(2, 200, "12"),
    ],
)
def test_validate_before_deciding(failure):
    with pytest.raises(ValueError):
        decide(failure)
