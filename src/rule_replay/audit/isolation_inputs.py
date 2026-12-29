"""Small, credential-free observations from the two-way project isolation drill."""

from dataclasses import dataclass
from typing import Literal

RESOURCES = ("prompt", "review", "release", "experiment")
Case = tuple[str, str, str]
PLAN: tuple[Case, ...] = tuple(
    (source, peer, resource)
    for source, peer in (("alpha", "beta"), ("beta", "alpha"))
    for resource in RESOURCES
)


@dataclass(frozen=True)
class Probe:
    case: Case
    own_read: int | None
    peer_read: int | None
    mixed_read: int | None
    peer_write: int | None
    changed: bool | None


@dataclass(frozen=True)
class Assessment:
    status: Literal["isolated", "exposed", "inconclusive"]
    exposed: tuple[Case, ...] = ()
    gaps: tuple[Case, ...] = ()
