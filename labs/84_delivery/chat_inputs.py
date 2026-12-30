"""One turn, already scoped to one private channel. No message content."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Observation:
    role: Literal["buyer", "agent"]
    message_id: int


@dataclass(frozen=True)
class Delivery:
    status: Literal["confirmed", "incomplete", "duplicate", "conflict"]
    buyer: int
    agent: int
    repeated: int


SAMPLE = (Observation("buyer", 31), Observation("agent", 40), Observation("buyer", 31))
