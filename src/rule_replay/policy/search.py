"""Assemble search evidence before any labels are loaded. Do not prune the quick checks."""

from rule_replay.models import Delta, Retrieval, Scenario
from rule_replay.policy.retrieval import Source, merge_hits
from rule_replay.policy.selection import Selection
from rule_replay.policy.semantic import TOP_K, semantic_hits


def retrieve(cases: list[Scenario], changed: list[Delta], selection: Selection) -> Retrieval:
    keys = {c.key for c in changed}
    clauses = [part for c in changed for part in (c.before, c.after) if part]
    subjects = {c.subject for c in clauses}
    terms = {
        term
        for term in ("반품", "구매", "수령", "품질", "신청")
        if any(term in c.quote for c in clauses)
    }
    hits: dict[Source, list[str]] = {
        "clause": [c.id for c in cases if keys.intersection(c.references)],
        "keyword": [c.id for c in cases if any(term in c.question for term in terms)],
        "required": [*selection.direct, *selection.boundary, *selection.guard, *selection.review],
    }
    status = "not_applicable"
    if subjects:
        ranked = semantic_hits(cases, subjects)
        if ranked is None:
            status = "unavailable"
        else:
            hits["semantic"] = ranked
            status = "ready"
    return Retrieval(
        matches=merge_hits([c.id for c in cases], hits),
        semantic_status=status,
        top_k=TOP_K,
    )
