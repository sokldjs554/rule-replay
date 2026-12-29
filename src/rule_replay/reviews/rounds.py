"""Independent development ballots. No agent predictions or draft answers in the task view."""

import re
import time
import unicodedata
from collections import Counter
from typing import Annotated, Literal, Self
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import Field, TypeAdapter, field_validator, model_validator
from sqlalchemy import Connection, Engine
from sqlalchemy.exc import IntegrityError

from rule_replay import db, projects, store
from rule_replay.models import Contract, Document, Key, Outcome, Scenario, Workspace
from rule_replay.policy.document import digest
from rule_replay.reviews.metrics import Versions, by_version

Seat = Literal["a", "b", "arbiter"]
Stage = Literal["open", "waiting", "conflict", "agreed", "resolved"]
Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class Packet(Contract):
    before: Document
    after: Document
    cases: list[Scenario]
    source: Hash
    oracle_revision: Key
    oracle_digest: Hash
    split: Literal["dev"] = "dev"

    @model_validator(mode="after")
    def unique(self) -> Self:
        def normalize(text):
            return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).casefold())

        for values in (
            [c.id for c in self.cases],
            [c.family for c in self.cases],
            [normalize(c.question) for c in self.cases],
        ):
            if len(values) != len(set(values)):
                raise ValueError("Duplicate review inputs")
        for case in self.cases:
            for doc in (self.before, self.after):
                if case.references != [c.key for c in doc.clauses if c.subject == case.product]:
                    raise ValueError("Unbound review source")
        return self


def packet(ws: Workspace) -> Packet:
    extra = TypeAdapter(list[Scenario]).validate_json(store.data_file("review_cases"))
    cases = [c for c in ws.cases if c.intent == "return"] + extra
    return Packet(
        before=ws.comparison.before,
        after=ws.comparison.after,
        cases=sorted(cases, key=lambda c: c.id != "T01"),
        source=ws.oracle.dataset_digest,
        oracle_revision=ws.oracle.revision,
        oracle_digest=digest(ws.oracle.model_dump(mode="json")),
    )


class Ballot(Contract):
    old: Outcome
    new: Outcome
    note: str = Field(min_length=5, max_length=200)
    clause: Key

    @field_validator("note")
    @classmethod
    def synthetic_only(cls, value: str) -> str:
        value = value.strip()
        if (
            len(value) < 5
            or not re.fullmatch(r"[가-힣0-9 .,·!?()\n]+", value)
            or len(re.sub(r"\D", "", value)) > 6
            or len(re.findall("[가-힣]", value)) < 4
        ):
            raise ValueError("Use a short synthetic Korean explanation")
        return value


class Submission(Ballot):
    target: Hash


class Vote(Ballot):
    seat: Seat
    at: int


class Item(Contract):
    case: Scenario
    stage: Stage
    submitted: bool
    votes: list[Vote]


class Stats(Contract):
    by_version: Versions
    paired: int
    agreed: int
    agreement: float | None
    kappa: float | None
    ambiguous: int
    finalized: int


class Sheet(Contract):
    id: Key
    target: Hash
    seat: Seat
    before: Document
    after: Document
    items: list[Item]
    stats: Stats
    current: bool
    ready: bool
    scope: Literal["sandbox-draft"] = "sandbox-draft"


def result(v: Ballot):
    return (v.old, v.new)


def stage(votes: dict[str, Vote]) -> Stage:
    if "arbiter" in votes:
        return "resolved"
    if len(votes) < 2:
        return "waiting" if votes else "open"
    return "agreed" if result(votes["a"]) == result(votes["b"]) else "conflict"


def final(votes: dict[str, Vote]) -> Vote | None:
    if stage(votes) == "agreed":
        return votes["a"]
    return votes.get("arbiter")


def metrics(grouped: dict[str, dict[str, Vote]]) -> Stats:
    def ballot(seat: Seat):
        return {key: votes.get(seat) for key, votes in grouped.items()}

    versions = by_version(grouped, ballot("a"), ballot("b"))
    # Preserve the joint classification (old, new) for existing consumers.
    groups = grouped.values()
    pairs = [(result(v["a"]), result(v["b"])) for v in groups if "a" in v and "b" in v]
    n = len(pairs)
    agreed = sum(a == b for a, b in pairs)
    left, right = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    chance = sum(left[k] * right[k] for k in left)
    labels = [v for group in groups if (v := final(group))]
    return Stats(
        by_version=versions,
        paired=n,
        agreed=agreed,
        agreement=agreed / n if n else None,
        kappa=(agreed * n - chance) / (n * n - chance) if n * n != chance else None,
        ambiguous=sum("검토" in result(v) for v in labels),
        finalized=len(labels),
    )


def create(conn: Connection) -> str:
    key = uuid4().hex
    body = packet(store.workspace(conn)).model_dump(mode="json")
    conn.execute(
        db.review_rounds.insert().values(
            project_id=store.project_id(), id=key, body=body, digest=digest([key, body])
        )
    )
    return key


def read(conn: Connection, key: str):
    row = conn.execute(store.selected(db.review_rounds, id=key)).one_or_none()
    if row is None:
        raise HTTPException(404, "검토 회차를 찾을 수 없습니다.")
    if row.digest != digest([key, row.body]):
        raise ValueError("Invalid review inputs")
    source = Packet.model_validate(row.body)
    groups: dict[str, dict[str, Vote]] = {c.id: {} for c in source.cases}
    for r in conn.execute(
        store.selected(db.review_votes, round_id=key).order_by(db.review_votes.c.seat)
    ):
        v = Vote.model_validate(r.body)
        if (
            r.digest != digest([row.digest, r.case_id, r.body])
            or r.seat != v.seat
            or r.case_id not in groups
        ):
            raise ValueError("Invalid ballot")
        groups[r.case_id][v.seat] = v
    for group in groups.values():
        if (
            "arbiter" in group
            and stage({k: v for k, v in group.items() if k != "arbiter"}) != "conflict"
        ):
            raise ValueError("Unbound adjudication")
    return source, row.digest, groups


def sheet(conn: Connection, key: str, seat: Seat) -> Sheet:
    source, target, groups = read(conn, key)
    current = source == packet(store.workspace(conn))
    items = []
    for case in source.cases:
        votes = groups[case.id]
        state = stage(votes)
        visible = state in ("conflict", "agreed", "resolved")
        items.append(
            Item(
                case=case,
                stage=state,
                submitted=seat in votes,
                votes=[v for v in votes.values() if visible or v.seat == seat],
            )
        )
    stats = metrics(groups)
    return Sheet(
        id=key,
        target=target,
        seat=seat,
        before=source.before,
        after=source.after,
        current=current,
        items=items,
        stats=stats,
        ready=stats.finalized == len(items),
    )


def submit(conn: Connection, key: str, seat: Seat, case_id: str, body: Submission):
    source, target, groups = read(conn, key)
    if body.target != target or source != packet(store.workspace(conn)):
        raise HTTPException(409, "검토 대상이 변경됐습니다. 새 회차가 필요합니다.")
    case = next((c for c in source.cases if c.id == case_id), None)
    if not case or case.references != [body.clause]:
        raise HTTPException(422, "사례와 근거 조항을 확인하세요.")
    votes = groups[case_id]
    if seat in votes or (seat == "arbiter" and stage(votes) != "conflict"):
        raise HTTPException(409, "이미 제출했거나 조정 대상이 아닙니다.")
    vote = Vote(**body.model_dump(exclude={"target"}), seat=seat, at=int(time.time()))
    raw = vote.model_dump(mode="json")
    try:
        conn.execute(
            db.review_votes.insert().values(
                project_id=store.project_id(),
                round_id=key,
                case_id=case_id,
                seat=seat,
                body=raw,
                digest=digest([target, case_id, raw]),
            )
        )
    except IntegrityError as error:
        raise HTTPException(409, "이미 제출한 판정입니다.") from error


def release_check(conn: Connection, ws: Workspace, key: str | None) -> tuple[bool, str | None]:
    """Require T01. Any additional started review of a release case must agree with its draft."""
    if key is None:
        return False, None
    source, target, groups = read(conn, key)
    evidence = {}
    confirmed = source == packet(ws) and "T01" in groups and bool(groups["T01"])
    for label in ws.oracle.labels:
        votes = groups.get(label.case_id, {})
        if votes:
            evidence[label.case_id] = [v.model_dump() for v in votes.values()]
            answer = final(votes)
            if not answer or result(answer) != (label.old, label.new):
                confirmed = False
    return confirmed, digest([target, evidence])


def snapshot(conn: Connection, key: str):
    source, target, groups = read(conn, key)
    labels = []
    for case in source.cases:
        votes = groups[case.id]
        answer = final(votes)
        if not answer:
            raise HTTPException(409, "모든 사례의 합의 또는 조정이 필요합니다.")
        labels.append(
            dict(
                case_id=case.id,
                old=answer.old,
                new=answer.new,
                evidence=[v.model_dump() for v in votes.values()],
            )
        )
    body = dict(
        status="sandbox-draft",
        round_id=key,
        target=target,
        source=source.model_dump(mode="json"),
        labels=labels,
        stats=metrics(groups).model_dump(mode="json"),
    )
    return {"digest": digest(body), "snapshot": body}


def routes(database: Engine) -> APIRouter:
    router = APIRouter(prefix="/v1/reviews", tags=["sandbox reviews"])

    @router.post("", status_code=201, dependencies=[projects.require("approve")])
    def start() -> Sheet:
        with database.begin() as conn:
            return sheet(conn, create(conn), "a")

    @router.get("/{key}/snapshot")
    def export(key: Key):
        with database.connect() as conn:
            return snapshot(conn, key)

    @router.get("/{key}/seats/{seat}")
    def inspect(key: Key, seat: Seat) -> Sheet:
        with database.connect() as conn:
            return sheet(conn, key, seat)

    @router.post(
        "/{key}/seats/{seat}/{case_id}",
        status_code=201,
        dependencies=[projects.require("approve")],
    )
    def vote(key: Key, seat: Seat, case_id: Key, body: Submission) -> Sheet:
        with database.begin() as conn:
            submit(conn, key, seat, case_id, body)
            return sheet(conn, key, seat)

    return router
