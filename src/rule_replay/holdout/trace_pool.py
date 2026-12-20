"""Make local unlabeled travel and consent drafts. Never publish them or score their outcomes."""

import argparse
import random
import secrets
from itertools import product
from pathlib import Path
from typing import Literal

from pydantic import Field

from rule_replay.compare.consent_review import Event, Proof
from rule_replay.compare.travel_review import Notice
from rule_replay.holdout.trace_overlap import Pair, review_pairs
from rule_replay.holdout.traces import (
    Booking,
    Evidence,
    Memory,
    Trace,
    development,
    exact,
    references,
    tokens,
)
from rule_replay.models import Contract, Key
from rule_replay.policy.document import digest

# Candidate quotas, not a count of independent or reviewed families.
QUOTAS = {"travel": (10, 15), "consent": (10, 20)}
ACTIONS = {
    "issue": ("flight", 1, "issued"),
    "book": ("hotel", 1, "booked"),
    "cancel": ("hotel", 2, "cancelled"),
}


class Candidate(Contract):
    id: Key
    family: Key
    split: Literal["calibration", "locked"]
    evidence: Evidence

    def trace(self) -> Trace:
        return Trace(
            id=self.id,
            domain=self.evidence.domain,
            split=self.split,
            family=self.family,
            tokens=tokens(self.evidence),
        )


class Draft(Contract):
    protocol: Literal["trace-draft-v1"] = "trace-draft-v1"
    seed: str = Field(pattern="^[a-f0-9]{32}$")
    references_hash: str
    candidates: tuple[Candidate, ...]
    release_evidence: Literal[False] = False


def family(item: Evidence) -> str:
    """Coarse structural grouping, independent of order IDs and post-run diagnoses."""
    if isinstance(item, Booking):
        # Ignore arrival order and redelivery of the same receipt.
        unique = {n.event_id: n.state for n in item.notices}
        key = (item.effects, sorted(unique.values()))
    else:
        # A new version number or a different storage probe alone creates no new family.
        key = tuple((e.kind, e.purpose) for e in item.events)
    return digest([item.domain, key])[:24]


def _booking(rng: random.Random) -> Booking:
    effects = rng.choice(
        [
            ("issue", "book", "cancel"),
            ("issue", "book"),
            ("book", "cancel"),
            ("issue", "issue", "book", "cancel"),
            ("issue", "book", "cancel", "book"),
            ("issue", "book", "cancel", "cancel"),
            ("book", "issue", "cancel"),
        ]
    )
    available = []
    for i, action in enumerate(effects):
        resource, revision, state = ACTIONS[action]
        available.append(
            Notice(event_id=f"N{i + 1}", resource=resource, revision=revision, state=state)
        )
    received = rng.sample(available, rng.randint(1, len(available)))
    if rng.choice([True, False]):
        received.append(rng.choice(received))
    rng.shuffle(received)
    return Booking(effects=effects if rng.randrange(5) else None, notices=tuple(received))


def _memory(rng: random.Random) -> Memory:
    purpose, other = rng.sample(["support", "recommend"], 2)
    events = []

    def add(kind, p, rev):
        events.append(Event(seq=len(events) + 1, kind=kind, purpose=p, revision=rev))

    add("grant", purpose, 1)
    add("grant", other, 1)
    add("schedule", purpose, 1)
    if rng.randrange(2):
        add("dispatch", purpose, 1)
    add("withdraw", purpose, 2)
    if rng.randrange(2):
        add("read", other, 1)
    if rng.randrange(2):
        add("grant", purpose, 3)
        if rng.randrange(2):
            add("schedule", purpose, 3)
    add(
        rng.choice(["read", "reuse", "blocked", "dispatch"]),
        purpose,
        rng.choice([1, 3]) if any(e.revision == 3 for e in events) else 1,
    )
    if rng.randrange(2):
        add("withdraw", other, 2)
        add(rng.choice(["read", "blocked"]), other, 1)
    events.append(Event(seq=len(events) + 1, kind="delete"))
    paths = dict.fromkeys(Proof.model_fields, "clear")
    if rng.randrange(2):
        paths[rng.choice(sorted(paths))] = rng.choice(["present", "unknown"])
    return Memory(events=tuple(events), proof=Proof(**paths))


def generate(seed: str) -> Draft:
    rng = random.Random(seed)
    public = references()
    seen = {family(v) for v in public.values()}
    rows = []
    for domain, generate_one in (("travel", _booking), ("consent", _memory)):
        calibration, locked = QUOTAS[domain]
        for _ in range(5000):
            item = generate_one(rng)
            group = family(item)
            if group in seen:
                continue
            seen.add(group)
            rows.append(
                Candidate(
                    id="X" + digest([seed, group])[:16],
                    family=group,
                    split="calibration" if calibration else "locked",
                    evidence=item,
                )
            )
            if calibration:
                calibration -= 1
            else:
                locked -= 1
            if not calibration and not locked:
                break
        else:
            raise ValueError("후보 수 부족")
    rng.shuffle(rows)
    dev = development(public)
    if exact(dev + tuple(r.trace() for r in rows)):
        raise ValueError("분할 간 중복")
    return Draft(
        seed=seed,
        references_hash=digest([t.model_dump(mode="json") for t in dev]),
        candidates=tuple(rows),
    )


def create(folder: Path) -> Draft:
    draft = generate(secrets.token_hex(16))
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    with (folder / "draft.json").open("x", encoding="utf8") as file:
        file.write(draft.model_dump_json(indent=2) + "\n")
    return draft


def check(folder: Path) -> Draft:
    try:
        draft = Draft.model_validate_json((folder / "draft.json").read_bytes())
        if draft != generate(draft.seed):
            raise ValueError
    except (ValueError, OSError):
        raise ValueError("후보 파일 또는 개발 기준이 달라 재현할 수 없습니다.") from None
    return draft


class ReviewQueue(Contract):
    """Private pointers into the verified draft and public references. No votes or outcomes."""

    draft_hash: str
    threshold: Literal[90] = 90
    pairs: tuple[Pair, ...]
    release_evidence: Literal[False] = False


def expected_queue(draft: Draft) -> ReviewQueue:
    rows = development(references()) + tuple(c.trace() for c in draft.candidates)
    return ReviewQueue(
        draft_hash=digest(draft.model_dump(mode="json")), pairs=review_pairs(rows, 90)
    )


def queue_bytes(queue: ReviewQueue) -> bytes:
    return (queue.model_dump_json(indent=2) + "\n").encode()


def audit(folder: Path) -> ReviewQueue:
    queue = expected_queue(check(folder))
    path = folder / "overlap-90.json"
    payload = queue_bytes(queue)
    try:
        with path.open("xb") as output:
            output.write(payload)
    except FileExistsError:
        if path.read_bytes() != payload:
            raise ValueError("기존 검토 목록이 현재 회차의 검사 결과와 다릅니다.") from None
    return queue


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("create", "check", "audit"))
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "audit":
            queue = audit(args.folder)
            print("검토 대상", len(queue.pairs), "쌍 · 90% 이상 · 독립 검토 전 · 배포 근거 제외")
            return
        draft = (create if args.action == "create" else check)(args.folder)
    except (OSError, ValueError):
        parser.error("새 폴더 사용 여부와 기존 후보 파일, 검토 목록과 개발 기준을 확인하세요.")
    for domain, split in product(QUOTAS, ("calibration", "locked")):
        print(
            domain,
            split,
            sum(r.evidence.domain == domain and r.split == split for r in draft.candidates),
        )
    print("미검수 합성 후보 · 독립 검토 전 · 배포 근거 제외")


if __name__ == "__main__":
    main()
