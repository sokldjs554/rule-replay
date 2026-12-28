"""Sandbox-only rollback. Compare the original writer, request and active route at write time."""

from dataclasses import replace

from rule_replay.experiments.handoff_attribution_inputs import binding, validate_ticket
from rule_replay.experiments.handoff_attribution_store import Journal
from rule_replay.experiments.handoff_containment_inputs import Undo
from rule_replay.experiments.handoff_promotion_inputs import Route, validate_route
from rule_replay.experiments.handoff_promotion_store import FIELDS


def restore(log: Journal, undo: Undo, *, rollback=False) -> Route | None:
    if not isinstance(undo, Undo):
        raise ValueError("복구 요청을 확인하세요.")
    validate_ticket(undo.ticket)
    validate_route(undo.expected)
    r, ticket = undo.expected, undo.ticket
    before = ticket.change.expected
    if r != replace(before, revision=before.revision + 1, percent=5):
        return None
    if r.revision + 1 >= 2**62 or r.generation + 1 >= 2**62:
        raise ValueError("복구 경로의 번호를 확인하세요.")
    db = log.db
    db.execute(db.worker, "BEGIN")
    try:
        row = db.execute(
            db.worker,
            "UPDATE {table} SET percent=0,generation=generation+1,revision=revision+1,"
            "approved_bundle=NULL,approved_generation=NULL,reviewer=NULL,approved_at=NULL "
            "WHERE id=1 AND bundle=? AND generation=? AND revision=? AND percent=5 "
            "AND EXISTS (SELECT 1 FROM {table}_log j WHERE j.operation=? AND j.binding=? "
            "AND j.bundle=? AND j.generation=? AND j.revision=? AND j.percent=5) "
            "RETURNING " + FIELDS,
            (
                r.bundle,
                r.generation,
                r.revision,
                ticket.operation,
                binding(ticket.change),
                r.bundle,
                r.generation,
                r.revision,
            ),
        ).fetchone()
    except BaseException:
        db.execute(db.worker, "ROLLBACK")
        raise
    db.execute(db.worker, "ROLLBACK" if rollback else "COMMIT")
    return Route(*row) if row and not rollback else None


def approval_cleared(log: Journal) -> bool:
    db = log.db
    row = db.execute(
        db.observer,
        "SELECT approved_bundle,approved_generation,reviewer,approved_at FROM {table} WHERE id=1",
    ).fetchone()
    return row == (None, None, None, None)
