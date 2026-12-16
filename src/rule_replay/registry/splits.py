"""Reserve synthetic evaluation inputs without retaining their text or expected answers."""

import json
from dataclasses import asdict
from typing import Literal

from fastapi import HTTPException
from pydantic import Field, field_validator
from sqlalchemy import Connection

from rule_replay import db, store
from rule_replay.adapters import desk
from rule_replay.models import Contract, Key
from rule_replay.policy.document import digest
from rule_replay.registry.leakage import Case, find_leaks, normalize
from rule_replay.registry.storage import Hash, append, checked, events, put

STREAM = "split-reservations"


class Candidate(Contract):
    id: Key
    family: Key
    split: Literal["calibration", "locked"]
    text: str = Field(min_length=1, max_length=1600)

    @field_validator("text")
    @classmethod
    def canonical(cls, value: str) -> str:
        return normalize(value)


class Batch(Contract):
    cases: list[Candidate] = Field(min_length=1, max_length=500)


class Reservation(Batch):
    check_id: Hash


def development(conn: Connection) -> list[Case]:
    """Cover all published inputs, including review-only, control and past snapshots."""
    rows = set()

    def add(item):
        rows.add(
            Case(
                item["id"],
                "dev",
                item.get("family", item["id"]),
                digest(normalize(item["question"])),
            )
        )

    for case in store.load_cases(conn):
        add(case.model_dump())
    for case in [*json.loads(store.data_file("review_cases")), *desk.cases()]:
        add(case)
    for row in conn.execute(store.selected(db.registry_objects, kind="dataset")):
        for item in checked(row)["inputs"]:
            add(item)
    # A revised development case may have multiple historical versions. Never discard one.
    result = []
    seen = set()
    for case in sorted(rows, key=lambda c: (c.id, c.family, c.text)):
        if case.id in seen:
            case = Case(f"{case.id}@{len(result)}", "dev", case.family, case.text)
        seen.add(case.id)
        result.append(case)
    return result


def inspect(conn: Connection, body: Batch | None = None):
    log = events(conn, STREAM)
    prior = []
    if log:
        manifests = {
            row.id: checked(row)
            for row in conn.execute(store.selected(db.registry_objects, kind="split"))
        }
        for event in log:
            if event.object_id not in manifests:
                raise HTTPException(409, "분할 예약 이력을 확인할 수 없습니다.")
            prior.extend(Case(**c) for c in manifests[event.object_id]["cases"])
    dev = development(conn)
    new = [Case(c.id, c.split, c.family, digest(c.text)) for c in body.cases] if body else []
    # Hashing preserves equality for normalized questions. No candidate text enters storage.
    rows = sorted(dev + prior + new, key=lambda c: c.id)
    if len({r.id for r in rows}) != len(rows):
        raise HTTPException(409, "이미 사용된 사례 ID입니다. 새로운 ID를 지정하세요.")
    leaks = find_leaks(rows)
    revision = log[0].revision if log else 0
    check_id = digest([STREAM, revision, [asdict(c) for c in rows]])
    return {
        "check_id": check_id,
        "revision": revision,
        "counts": {
            name: sum(r.split == name for r in rows) for name in ("dev", "calibration", "locked")
        },
        "groups": leaks,
        "clear": not leaks,
    }, new


def reserve(conn: Connection, body: Reservation):
    report, new = inspect(conn, body)
    if report["check_id"] != body.check_id:
        raise HTTPException(409, "검사 후 입력이나 비교 대상이 변경됐습니다. 다시 검사하세요.")
    if not report["clear"]:
        raise HTTPException(409, "분할 간 누출을 해소한 뒤 다시 검사하세요.")
    frozen = {
        "check_id": body.check_id,
        "cases": [asdict(c) for c in sorted(new, key=lambda c: c.id)],
    }
    key = put(conn, "split", frozen)
    # An append racing another reservation rolls back the whole transaction.
    append(conn, STREAM, report["revision"], key, "reserve")
    return {
        "id": key,
        "revision": report["revision"] + 1,
        "status": "reserved",
        "counts": report["counts"],
    }


def guard(conn: Connection):
    if not conn.execute(store.selected(db.registry_events, stream=STREAM).limit(1)).first():
        return
    report, _ = inspect(conn)
    if not report["clear"]:
        raise HTTPException(409, "개발 데이터가 예약된 평가 입력과 겹칩니다.")
