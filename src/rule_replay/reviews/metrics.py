"""Project paired, unadjudicated ballots onto the two policy versions."""

from collections.abc import Iterable, Mapping
from typing import Protocol

from rule_replay.models import Contract, Outcome
from rule_replay.reviews.agreement import Agreement, measure


class Ratings(Protocol):
    @property
    def old(self) -> Outcome: ...

    @property
    def new(self) -> Outcome: ...


class Versions(Contract):
    old: Agreement
    new: Agreement


def by_version(
    case_ids: Iterable[str],
    left: Mapping[str, Ratings | None],
    right: Mapping[str, Ratings | None],
) -> Versions:
    # Include rows that neither reviewer filled in so the missing count covers the packet.
    ids = tuple(case_ids)

    def project(ballot, field):
        return {key: getattr(ballot.get(key), field, None) for key in ids}

    return Versions(
        old=measure(project(left, "old"), project(right, "old")),
        new=measure(project(left, "new"), project(right, "new")),
    )
