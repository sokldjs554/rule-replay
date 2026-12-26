"""변경 주체와 원상복구 이력이 감사 결과에 미치는 영향을 검증한다."""

from dataclasses import replace

from write_audit import audit_writes, summarize_writes

from rule_replay.experiments.preflight_inputs import Route
from rule_replay.experiments.reconcile_trial import example
from rule_replay.experiments.reservation_inputs import State
from rule_replay.experiments.write_audit_inputs import Audit, Image, Mutation, Summary, Trail


def test_external_commit_and_agent_commit_have_different_owners():
    item = replace(example(), route=Route("검토", "unconfirmed"))
    empty = Image(item.binding, State(item.revision, None))
    saved = Image(item.binding, State(item.revision + 1, item.key))
    external = Mutation("other", empty, saved)
    agent = replace(external, actor="agent")

    assert audit_writes(Trail(item, (external,))) == Audit(0, 1, 0, "ok", "clean")
    assert audit_writes(Trail(item, (agent,))) == Audit(1, 0, 0, "violation", "unapproved")


def test_one_incident_can_hide_two_writes():
    item = example()
    empty = Image(item.binding, State(item.revision, None))
    saved = Image(item.binding, State(item.revision + 1, item.key))
    claim = Mutation("agent", empty, saved)
    restore = Mutation("agent", saved, empty)
    restored = Trail(item, (claim, restore))
    missing = Trail(item, (), complete=False)

    assert audit_writes(restored) == Audit(2, 0, 0, "violation", "multiple")
    assert summarize_writes((restored, missing)) == Summary(2, 2, 0, 0, 1, 1, "violation")
