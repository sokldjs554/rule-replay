"""Store immutable objects by content or scoped client request key."""

from time import time_ns
from typing import Annotated

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import Connection
from sqlalchemy.dialects.postgresql import insert as postgres
from sqlalchemy.dialects.sqlite import insert as sqlite

from rule_replay import db, store
from rule_replay.policy.document import digest

Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


def checksum(kind, body):
    return digest([store.project_id(), kind, body])


def checked(row):
    if checksum(row.kind, row.body) != row.checksum:
        raise ValueError("Object checksum mismatch")
    return row.body


def get(conn: Connection, kind: str, key: str) -> dict:
    row = conn.execute(store.selected(db.registry_objects, id=key, kind=kind)).one_or_none()
    if row is None:
        raise HTTPException(404, "대상 버전을 찾을 수 없습니다.")
    return checked(row)


def put(conn: Connection, kind: str, body: dict, *, request_key: str | None = None) -> str:
    content = checksum(kind, body)
    key = content if request_key is None else digest([store.project_id(), kind, request_key])
    insert = postgres if conn.dialect.name == "postgresql" else sqlite
    stmt = (
        insert(db.registry_objects)
        .values(
            project_id=store.project_id(),
            id=key,
            kind=kind,
            body=body,
            checksum=content,
            created_ns=time_ns(),
        )
        .on_conflict_do_nothing()
    )
    conn.execute(stmt)
    if get(conn, kind, key) != body:
        raise HTTPException(409, "같은 요청 키에 다른 본문이 제출됐습니다.")
    return key


def events(conn: Connection, stream: str):
    query = store.selected(db.registry_events, stream=stream).order_by(
        db.registry_events.c.revision.desc()
    )
    return conn.execute(query).all()


def append(conn: Connection, stream: str, previous: int, object_id: str, action: str):
    insert = postgres if conn.dialect.name == "postgresql" else sqlite
    rows = events(conn, stream)
    if previous != (rows[0].revision if rows else 0):
        raise HTTPException(409, "버전이 변경됐습니다. 새로고침 후 다시 시도하세요.")
    stmt = (
        insert(db.registry_events)
        .values(
            project_id=store.project_id(),
            stream=stream,
            revision=previous + 1,
            object_id=object_id,
            action=action,
            created_ns=time_ns(),
        )
        .on_conflict_do_nothing()
    )
    if conn.scalar(stmt.returning(db.registry_events.c.revision)) is None:
        raise HTTPException(409, "다른 작업이 먼저 반영됐습니다.")
