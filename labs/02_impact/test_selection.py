import pytest
from sample import demo_inputs
from selection import Candidate, Selection, select_cases

from rule_replay.policy.window import Change

EXPAND = Change("expand", 8, 14)


@pytest.mark.parametrize("kind", ["expand", "shrink"])
def test_interval_and_its_neighbours(kind):
    cases = tuple(Candidate(str(d), "linked", d) for d in (6, 7, 8, 14, 15, 16))
    result = select_cases(Change(kind, 8, 14), cases)
    assert result == Selection(direct=("8", "14"), boundary=("7", "15"))


def test_preserve_order_and_input():
    rows = [Candidate("z", "linked", 13), Candidate("a", "linked", 10)]
    original = rows.copy()
    assert select_cases(EXPAND, rows) == Selection(direct=("z", "a"))
    assert rows == original


def test_protected_and_review_take_precedence_over_day():
    rows = [
        Candidate("F", "guard"),
        Candidate("T", "review", 10),
        Candidate("S", "outside", 10),
        Candidate("G", "guard", 8),
    ]
    assert select_cases(EXPAND, rows) == Selection(review=("T",), guard=("F", "G"))


def test_missing_linked_day():
    assert select_cases(EXPAND, [Candidate("X", "linked")]) == Selection(review=("X",))


def test_uncertain_change():
    rows = [Candidate("B", "linked", 1), Candidate("A", "review"), Candidate("G", "guard")]
    assert select_cases(Change("review"), rows) == Selection(review=("B", "A"), guard=("G",))


def test_same_window_keeps_independent_review_and_controls():
    rows = [Candidate("X", "linked", 9), Candidate("Y", "guard"), Candidate("Z", "review")]
    assert select_cases(Change("same"), rows) == Selection(review=("Z",), guard=("Y",))


def test_duplicate_ids():
    with pytest.raises(ValueError):
        select_cases(EXPAND, [Candidate("A", "outside"), Candidate("A", "guard")])


def test_empty_input():
    assert select_cases(EXPAND, []) == Selection()


def test_single_day_interval():
    cases = [Candidate(str(d), "linked", d) for d in (0, 1, 2)]
    assert select_cases(Change("expand", 1, 1), cases) == Selection(
        direct=("1",), boundary=("0", "2")
    )


def test_demo_integration():
    change, rows = demo_inputs()
    assert select_cases(change, rows) == Selection(
        review=("T01",),
        direct=("R10", "R08", "R14"),
        boundary=("R15", "R07"),
        guard=("F72", "F48", "F49"),
    )


def test_same_window_still_reviews_missing_day():
    """정책이 같아도 날짜가 없는 연결 사례를 검토 대상에서 빼면 안 된다."""
    rows = [Candidate("A", "linked"), Candidate("B", "linked", 0)]
    assert select_cases(Change("same"), rows) == Selection(review=("A",))


def test_duplicate_ids_among_excluded_cases():
    """선정 결과가 비어 있어도 제외된 사례끼리의 ID 중복을 검사해야 한다."""
    rows = [Candidate("X", "linked", 5), Candidate("X", "outside")]
    with pytest.raises(ValueError):
        select_cases(EXPAND, rows)
