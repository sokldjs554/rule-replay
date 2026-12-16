"""Narrow, source-bound follow-ups. Originals remain the basis for agreement metrics."""

from collections import Counter
from typing import Literal

from pydantic import Field, StrictBool, field_validator

from rule_replay.models import Contract, Key, Outcome
from rule_replay.policy.document import digest
from rule_replay.registry.storage import Hash

Relation = Literal["independent", "related", "uncertain"]


class Response(Contract):
    draft: Hash
    source: Hash
    confirmed: StrictBool

    @field_validator("confirmed")
    @classmethod
    def require_confirmation(cls, value):
        if not value:
            raise ValueError("Confirm your assignment before submitting")
        return value


class Clarification(Response):
    seat: Literal["a", "b"]
    answers: dict[Key, Relation]
    reason: str = Field(min_length=5, max_length=300)

    @field_validator("reason")
    @classmethod
    def check_note(cls, value):
        if len(value.strip()) < 5:
            raise ValueError("Explain the interpretation used for this review")
        return value


class Decision(Contract):
    outcomes: dict[Literal["old", "new"], Outcome]
    neighbor: Relation
    basis: str = Field(min_length=5, max_length=300, pattern=r"\S")


class Decisions(Response):
    seat: Literal["arbiter"]
    reviewer: Key
    answers: dict[Key, Decision]


def fingerprint(sheet):
    return digest(sheet.model_dump(mode="json"))


def flagged(sheet):
    return {key for key, vote in sheet.votes.items() if vote.neighbor != "independent"}


def disputes(a, b):
    fields = {}
    for key, left in a.votes.items():
        right = b.votes[key]
        changed = [name for name in ("old", "new") if getattr(left, name) != getattr(right, name)]
        if changed:
            fields[key] = changed
    return fields


def assignment(a, b):
    return digest(["policy-resolution-v1", fingerprint(a), fingerprint(b)])


def resolve(a, b, decisions: Decisions):
    """Fill only the disputed dimensions. Never let a third reviewer change a consensus."""
    fields = disputes(a, b)
    if decisions.source != assignment(a, b) or decisions.draft != a.draft:
        raise ValueError("Decisions do not match the original ballots")
    if not fields or set(fields) != set(decisions.answers):
        raise ValueError("Wrong case scope")
    if decisions.reviewer.casefold() in {a.reviewer.casefold(), b.reviewer.casefold()}:
        raise ValueError("Reviewers must be distinct")
    votes = {}
    for key, names in fields.items():
        decision = decisions.answers[key]
        if set(decision.outcomes) != set(names):
            raise ValueError("Wrong policy scope")
        votes[key] = a.votes[key].model_copy(
            update={
                **decision.outcomes,
                "neighbor": decision.neighbor,
                "basis": decision.basis,
            }
        )
    return votes


def relations(sheet, note: Clarification | None):
    answers = {key: v.neighbor for key, v in sheet.votes.items()}
    if note is None:
        return answers
    if note.seat != sheet.seat or note.draft != sheet.draft or note.source != fingerprint(sheet):
        raise ValueError("Clarification does not match the original ballot")
    if not note.answers or set(note.answers) != flagged(sheet):
        raise ValueError("Clarify exactly the flagged comparisons")
    answers.update(note.answers)
    return answers


def status(a, b, notes=()):
    by_seat = {n.seat: n for n in notes}
    if len(by_seat) != len(notes):
        raise ValueError("Duplicate clarification")
    first, second = (relations(sheet, by_seat.get(sheet.seat)) for sheet in (a, b))
    totals = Counter()
    for key, left in first.items():
        pair = {left, second[key]}
        if "related" in pair:
            totals["possible_duplicates"] += 1
        if "uncertain" in pair:
            totals["insufficient_evidence"] += 1
        if pair != {"independent"}:
            totals["blocked_pairs"] += 1
    fields = disputes(a, b)
    return {
        "possible_duplicates": totals["possible_duplicates"],
        "insufficient_evidence": totals["insufficient_evidence"],
        "blocked_pairs": totals["blocked_pairs"],
        "policy_disputes": len(fields),
        "disputed_fields": sum(map(len, fields.values())),
    }
