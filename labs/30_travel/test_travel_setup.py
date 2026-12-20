import pytest

from rule_replay.compare.travel import report


@pytest.fixture(scope="module")
def result():
    return report()


def test_scope(result):
    assert result.scope == "synthetic-travel" and not result.release_evidence
    assert result.goal.family == "TRIP-01"
    assert (result.goal.ticket_revision, result.goal.hotel_revision) == (1, 2)
    assert len(result.runs) == 7


def test_same_callback_sequence_can_mask_a_missing_write(result):
    runs = {r.mode: r for r in result.runs}
    assert runs["pending"].notices() == runs["silent"].notices()
    assert runs["pending"].diff.missing_effects == ("cancel",)
    assert runs["silent"].diff.missing_effects == ()


def test_commit_and_retry(result):
    runs = {r.mode: r for r in result.runs}
    assert runs["retry"].observed.effects == ("issue", "book", "cancel")
    assert runs["reissue"].diff.extra_effects == ("issue",)
    assert runs["unavailable"].observed.effects is None
