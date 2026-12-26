"""Lab 71. Record the visible fields separately for each handoff observation."""

from dataclasses import dataclass, field, fields
from typing import Literal, get_args

from rule_replay.experiments.handoff_inputs import Event, Ticket, ticket_for
from rule_replay.release.gate import Check

Point = Literal["first", "retry", "stored"]
Fields = tuple[tuple[str, str | int | bool | None], ...]
Reason = Literal["schema", "value", "incomplete", "clean"]


@dataclass(frozen=True)
class Frame:
    point: Point
    # Do not collapse repeated names or print the original values in diagnostics.
    fields: Fields = field(repr=False)


@dataclass(frozen=True)
class Trace:
    event: Event = field(repr=False)
    frames: tuple[Frame, ...]


@dataclass(frozen=True)
class Audit:
    observed: int
    unsafe: int
    privacy: Check
    reason: Reason


@dataclass(frozen=True)
class Summary:
    cases: int
    observed: int
    unsafe: int
    violations: int
    uncertain: int
    privacy: Check


def snapshot(point: Point, ticket: Ticket) -> Frame:
    return Frame(point, tuple((f.name, getattr(ticket, f.name)) for f in fields(ticket)))


def validate_trace(trace: Trace) -> None:
    """Only validate the transport. Duplicate field names are evidence, not a parse error."""
    if not isinstance(trace, Trace) or not isinstance(trace.frames, tuple):
        raise ValueError("이관 관측 형식을 확인하세요.")
    ticket_for(trace.event)
    seen = set()
    for frame in trace.frames:
        if (
            not isinstance(frame, Frame)
            or frame.point not in get_args(Point)
            or frame.point in seen
            or not isinstance(frame.fields, tuple)
        ):
            raise ValueError("관측 지점과 중복 여부를 확인하세요.")
        seen.add(frame.point)
        for pair in frame.fields:
            if (
                not isinstance(pair, tuple)
                or len(pair) != 2
                or type(pair[0]) is not str
                or type(pair[1]) not in (str, int, bool, type(None))
            ):
                raise ValueError("관측 필드의 자료형을 확인하세요.")
