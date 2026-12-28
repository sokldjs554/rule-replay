"""최초 저장 주체와 이후 개정 여부를 독립적으로 검증한다."""

from dataclasses import replace
from unittest.mock import Mock

from attribution import resolve_once

from rule_replay.experiments.handoff_attribution_inputs import Attribution
from rule_replay.experiments.handoff_attribution_trial import example


def test_peer_same_change_after_timeout():
    ticket, view = example()
    peer_id = "a" * 64
    assert peer_id != ticket.operation
    peer_receipt = replace(view.receipt, operation=peer_id)
    lookup = Mock(return_value=replace(view, receipt=peer_receipt))

    assert resolve_once(ticket, lookup) == Attribution("peer", "current")
    lookup.assert_called_once_with(ticket)
    assert lookup.call_args.args[0] is ticket


def test_return_to_five_is_not_current():
    ticket, view = example()
    later = replace(view.current, revision=4, percent=5)
    lookup = Mock(return_value=replace(view, current=later))

    assert resolve_once(ticket, lookup) == Attribution("self", "superseded")
    lookup.assert_called_once_with(ticket)
    assert lookup.call_args.args[0] is ticket
