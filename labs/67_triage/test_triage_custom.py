"""재시도 한도와 경쟁 요청의 접수 결과를 검증한다."""

from dataclasses import replace
from unittest.mock import Mock, call

from triage import recover_once

from rule_replay.experiments.reservation_inputs import State
from rule_replay.experiments.triage_inputs import Outcome, Proof
from rule_replay.experiments.triage_trial import example


def test_lock_after_a_retry_must_not_reset_budget():
    review = replace(example(), retries=1)
    claim, read = Mock(), Mock()

    assert recover_once(review, claim, read) == Outcome("handoff", "exhausted")
    claim.assert_not_called()
    read.assert_not_called()


def test_lost_reply_with_other_owner_is_not_my_receipt():
    review = example()
    other_key = "f" * 64 if review.intent.key != "f" * 64 else "0" * 64
    ledger = Mock()
    ledger.claim.side_effect = TimeoutError
    ledger.read.return_value = Proof(review.intent.binding, "primary", State(8, other_key))

    assert recover_once(review, ledger.claim, ledger.read) == Outcome("handoff", "occupied")
    assert ledger.mock_calls == [call.claim(), call.read()]
