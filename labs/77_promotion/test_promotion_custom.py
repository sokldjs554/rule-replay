"""승인 근거 변경과 전환 응답 유실을 검증한다."""

from dataclasses import replace
from unittest.mock import Mock

from promotion import promote_once

from rule_replay.experiments.handoff_promotion_inputs import Attempt, Change, bind
from rule_replay.experiments.handoff_promotion_trial import example
from rule_replay.release.gate import Decision


def test_same_count_different_review():
    review, current = example()
    updated = bind(replace(review.evidence, cutoff=7), review.request)
    current = replace(current, bundle=updated.request.bundle)
    switch = Mock()

    result = promote_once(updated, current, switch)

    assert result == Attempt(Decision("block", ("bundle",)), "denied")
    switch.assert_not_called()


def test_lost_reply_never_retries():
    review, current = example()
    stored = current

    def commit_then_timeout(change):
        nonlocal stored
        assert change.expected == stored
        stored = replace(stored, revision=stored.revision + 1, percent=5)
        raise TimeoutError

    switch = Mock(side_effect=commit_then_timeout)
    result = promote_once(review, current, switch)

    assert result == Attempt(Decision("pass", ()), "unknown")
    assert stored == replace(current, revision=current.revision + 1, percent=5)
    switch.assert_called_once_with(Change(current, review.request.approval, review.request.now))
