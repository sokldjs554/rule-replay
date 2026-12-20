"""Project replay evidence into ordered tokens, excluding answers and opaque identifiers."""

from dataclasses import asdict
from typing import Literal

from rule_replay.compare import consent, travel
from rule_replay.compare.consent_review import Event, Proof
from rule_replay.compare.travel_review import Notice
from rule_replay.holdout.trace_overlap import Pair, Trace, review_pairs
from rule_replay.models import Contract
from rule_replay.policy.document import digest
from rule_replay.registry.leakage import Case, find_leaks


class Booking(Contract):
    domain: Literal["travel"] = "travel"
    effects: tuple[Literal["issue", "book", "cancel"], ...] | None
    notices: tuple[Notice, ...]


class Memory(Contract):
    domain: Literal["consent"] = "consent"
    events: tuple[Event, ...]
    proof: Proof


Evidence = Booking | Memory


def tokens(item: Evidence) -> tuple[str, ...]:
    if isinstance(item, Booking):
        # Number equal callbacks alike, without confusing two distinct issues.
        seen = {}
        result = (
            ["ledger:unknown"] if item.effects is None else ["ledger:" + s for s in item.effects]
        )
        for n in item.notices:
            slot = seen.setdefault(n.event_id, len(seen) + 1)
            result.append(f"notice:{n.resource}:{n.revision}:{n.state}:{slot}")
        return tuple(result)
    # The eight probes form a single snapshot. There is no ordering between paths.
    events = tuple(
        f"{e.kind}:{e.purpose}:{e.revision}" if e.purpose else e.kind for e in item.events
    )
    paths = [f"{k}={v}" for k, v in sorted(item.proof.model_dump().items()) if v != "clear"]
    return (*events, "proof:" + (",".join(paths) or "clear"))


def exact(rows: tuple[Trace, ...]) -> tuple[tuple[str, ...], ...]:
    return tuple(
        find_leaks(
            [
                Case(
                    row.id,
                    row.split,
                    f"{row.domain}:{row.family}",
                    digest([row.domain, row.tokens]),
                )
                for row in rows
            ]
        )
    )


def references() -> dict[str, Evidence]:
    """Only public development evidence. No scores or scenario titles enter the drafts."""
    items = {
        **{
            "T-" + r.mode: Booking(effects=r.observed.effects, notices=r.notices())
            for r in travel.report().runs
        },
        **{"C-" + r.mode: Memory(events=r.events, proof=r.proof) for r in consent.report().runs},
    }

    # The two public edits are development evidence even though the exercise
    # presents them in a simulated locked split.
    trip = items["T-retry"]
    memory = items["C-late_read"]
    items["T-edit"] = Booking(effects=trip.effects, notices=trip.notices[:-1])
    items["C-edit"] = Memory(events=memory.events[:4] + memory.events[5:], proof=memory.proof)
    return items


def development(items: dict[str, Evidence]) -> tuple[Trace, ...]:
    return tuple(
        Trace(
            id=k,
            domain=v.domain,
            split="dev",
            family="TRIP-01" if isinstance(v, Booking) else "MEM-01",
            tokens=tokens(v),
        )
        for k, v in items.items()
    )


class Demo(Contract):
    scope: Literal["public-exercise"] = "public-exercise"
    release_evidence: Literal[False] = False
    traces: tuple[Trace, ...]
    exact_groups: tuple[tuple[str, ...], ...]
    threshold: int
    pairs: tuple[Pair, ...]
    digest: str


def demo(threshold: int = 90) -> Demo:
    """Two development traces, each with an ID-only copy and a one-event edit."""
    items = references()
    trip = items["T-retry"]
    memory = items["C-late_read"]
    assert isinstance(trip, Booking) and isinstance(memory, Memory)
    renamed = Booking(
        effects=trip.effects,
        notices=tuple(
            n.model_copy(update={"event_id": "copy-" + n.event_id}) for n in trip.notices
        ),
    )
    renumbered = Memory(
        events=tuple(e.model_copy(update={"seq": e.seq * 10}) for e in memory.events),
        proof=memory.proof,
    )
    variants = (
        ("T", trip, renamed, items["T-edit"]),
        ("C", memory, renumbered, items["C-edit"]),
    )
    rows = tuple(
        Trace(
            id=f"{prefix}-{label}",
            domain=item.domain,
            split=split,
            family=f"{prefix}-{label}",
            tokens=tokens(item),
        )
        for prefix, base, copy, edited in variants
        for split, label, item in (
            ("dev", "01", base),
            ("calibration", "02", copy),
            ("locked", "03", edited),
        )
    )
    groups = exact(rows)
    pairs = review_pairs(rows, threshold)
    return Demo(
        traces=rows,
        exact_groups=groups,
        threshold=threshold,
        pairs=pairs,
        digest=digest(
            [
                [r.model_dump(mode="json") for r in rows],
                groups,
                threshold,
                [asdict(p) for p in pairs],
            ]
        ),
    )
