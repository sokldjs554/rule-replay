import pytest
from sensitivity import Effect, Sensitivity, analyze_sensitivity
from sensitivity_demo import EXAMPLE


@pytest.mark.parametrize(
    "rows, expected",
    [
        ((), Sensitivity(0, None, None, None, None)),
        (EXAMPLE, Sensitivity(5, 0.6, -0.2, 0.8, 2)),
        ((Effect("A", 1, 1, 1),), Sensitivity(1, 1, 1, 1, None)),
        ((Effect("A", -1, 0, -1),), Sensitivity(1, -1, -1, 0, 1)),
        ((Effect("A", 0, 1, -1),), Sensitivity(1, 0, -1, 1, 0)),
        ((Effect("A", 1, -1, -1),), Sensitivity(1, 1, -1, 1, 1)),
        ((Effect("A", 1, -1, 1), Effect("a", -1, 0, -1)), Sensitivity(2, 0, -1, 0.5, 0)),
        ((Effect("X", -1, -1, 0), Effect("Y", -1, -1, 0)), Sensitivity(2, -1, -1, 0, 2)),
        ((Effect("X", 1, 0, 1), Effect("Y", 1, 1, 1)), Sensitivity(2, 1, 0.5, 1, None)),
        ((Effect("A", 1, 0, 1), Effect("B", 1, 1, -1)), Sensitivity(2, 1, -0.5, 1, 1)),
        (
            (Effect("A", -1, 0, -1), Effect("B", 0, 0, 1), Effect("C", -1, -1, -1)),
            Sensitivity(3, -2 / 3, -2 / 3, 0, 2),
        ),
    ],
)
def test_examples(rows, expected):
    result = analyze_sensitivity(rows)
    assert isinstance(result, Sensitivity)
    assert type(result.total) is int and result.total == expected.total
    assert type(result.min_changes) is type(expected.min_changes)
    assert result.min_changes == expected.min_changes
    for field in ("delta", "lower", "upper"):
        actual, target = getattr(result, field), getattr(expected, field)
        if target is None:
            assert actual is None
        else:
            assert actual == pytest.approx(target)


@pytest.mark.parametrize("family", ["", " \t", None, 1, " Q ", "Q"])
def test_family(family):
    with pytest.raises(ValueError):
        analyze_sensitivity((Effect(" Q", 1, 1, 1), Effect(family, 0, 0, 0)))


@pytest.mark.parametrize("value", [True, False, -2, 2, "0", 1.0, None])
@pytest.mark.parametrize("field", ["final", "review_a", "review_b"])
def test_invalid_effect_even_when_final_is_tied(field, value):
    values = dict(final=0, review_a=0, review_b=0)
    values[field] = value
    with pytest.raises(ValueError):
        analyze_sensitivity((Effect("Q", **values),))


def test_many_orders():
    rows = tuple(Effect(str(i), 1, -1, 0) for i in range(1001))
    assert analyze_sensitivity(rows) == Sensitivity(1001, 1.0, -1.0, 1.0, 501)
