"""Development-only manifests. Templates interpolate a closed list of case fields."""

import re
from typing import Literal, Self

from fastapi import HTTPException
from pydantic import Field, StrictInt, model_validator
from sqlalchemy import Connection

from rule_replay import db, store
from rule_replay.models import Contract, Key
from rule_replay.policy.document import digest
from rule_replay.registry import splits
from rule_replay.registry.storage import Hash, append, checked, events, get, put
from rule_replay.reviews import rounds

FIELDS = {
    "policy": "string",
    "question": "string",
    "version": "string",
    "limit": "integer",
    "unit": "string",
}
SLOT = re.compile(r"\{([a-z]+)\}")
DEFAULT = "정책 {version}\n{policy}\n문의 · {question}\n처리 근거와 확인된 접수 결과만 안내하세요."


class Prompt(Contract):
    template: str = Field(min_length=1, max_length=2400)
    parent: Hash | None = None

    @model_validator(mode="after")
    def safe(self) -> Self:
        names = set(SLOT.findall(self.template))
        plain = SLOT.sub("", self.template)
        if not {"policy", "question"} <= names <= FIELDS.keys() or "{" in plain or "}" in plain:
            raise ValueError("Unsupported template fields")
        if re.search(
            r"@|://|[A-Za-z0-9_-]{22,}|(?:\d[ .()-]*){7}|(?i:bearer|api[_ -]?key|password|sk-|ghp_)",
            plain,
        ) or any(ord(c) < 32 and c != "\n" for c in plain):
            raise ValueError("Use synthetic material only")
        return self


class Move(Contract):
    prompt_id: Hash
    revision: StrictInt = Field(ge=0)


class Dataset(Contract):
    cases: list[Key] = Field(min_length=1, max_length=39)
    review_id: Key | None = None
    parent: Hash | None = None


class Action(Contract):
    action: Literal["approve", "retire"]
    revision: StrictInt = Field(ge=0)


def render(prompt, ds, case_id):
    item = next((x for x in ds["inputs"] if x["id"] == case_id), None)
    if not item:
        raise HTTPException(422, "해당 판본에 없는 사례입니다.")
    texts = {}
    for arm, document in ds["policies"].items():
        clause = next(c for c in document["clauses"] if c["key"] == item["references"][0])
        fields = dict(
            question=item["question"],
            policy=clause["quote"],
            version=document["policy"]["version"],
            limit=clause["limit"],
            unit=clause["unit"],
        )
        texts[arm] = SLOT.sub(
            lambda match, fields=fields: str(fields[match[1]]), prompt["template"]
        )
    return texts


def dataset(conn: Connection, body: Dataset):
    if body.parent:
        get(conn, "dataset", body.parent)
    ws = store.workspace(conn)
    if body.review_id:
        archived = rounds.snapshot(conn, body.review_id)
        snap = archived["snapshot"]
        if snap["source"] != rounds.packet(ws).model_dump(mode="json"):
            raise HTTPException(409, "변경된 원문은 다시 검토하세요.")
        cases = snap["source"]["cases"]
        labels = snap["labels"]
        revision = archived["digest"]
    else:
        cases = [c.model_dump(mode="json") for c in ws.cases if c.intent == "return"]
        labels = [c.model_dump() for c in ws.oracle.labels]
        revision = digest(ws.oracle.model_dump(mode="json"))
    ids = set(body.cases)
    inputs = sorted([c for c in cases if c["id"] in ids], key=lambda c: c["id"])
    answers = {
        x["case_id"]: {"old": x["old"], "new": x["new"]} for x in labels if x["case_id"] in ids
    }
    if (
        len(body.cases) != len(ids)
        or len({x["family"] for x in inputs}) != len(ids)
        or ids != answers.keys()
    ):
        raise HTTPException(422, "중복 가족, 미검토 사례 또는 범위 밖 입력입니다.")
    if blocked(conn, inputs):
        raise HTTPException(409, "사용 제외된 사례가 포함돼 있습니다.")
    docs = {
        "before": ws.comparison.before.model_dump(mode="json"),
        "after": ws.comparison.after.model_dump(mode="json"),
    }
    frozen = dict(
        parent=body.parent,
        split="dev",
        review_id=body.review_id,
        source=revision,
        inputs=inputs,
        labels=answers,
        policies=docs,
        input_hash=digest(inputs),
        label_hash=digest(answers),
        schema_rev=1,
    )
    key = put(conn, "dataset", frozen)
    splits.guard(conn)
    return key


def prompt(conn, body: Prompt):
    if body.parent:
        get(conn, "prompt", body.parent)
    variables = {name: FIELDS[name] for name in sorted(set(SLOT.findall(body.template)))}
    ws = store.workspace(conn)
    sample = next(c for c in ws.cases if c.id == "R10")
    example = render(
        body.model_dump(),
        dict(
            inputs=[sample.model_dump()],
            policies={
                "before": ws.comparison.before.model_dump(),
                "after": ws.comparison.after.model_dump(),
            },
        ),
        "R10",
    )
    return put(
        conn,
        "prompt",
        dict(**body.model_dump(), variables=variables, example=example, schema_rev=1),
    )


def blocked(conn, inputs):
    streams = {"exclude/" + c["family"] for c in inputs}
    query = store.selected(db.registry_events).where(db.registry_events.c.stream.in_(streams))
    return conn.execute(query).first() is not None


def exclude(conn, key, case_id):
    # A synthetic family opt-out applies to all snapshots in this registry.
    dataset = get(conn, "dataset", key)
    case = next((c for c in dataset["inputs"] if c["id"] == case_id), None)
    if not case:
        raise HTTPException(404, "스냅샷에 없는 사례입니다.")
    stream = "exclude/" + case["family"]
    if not events(conn, stream):
        append(conn, stream, 0, key, "exclude")
    return {"status": "excluded", "family": case["family"]}


def dataset_status(conn, key):
    if blocked(conn, get(conn, "dataset", key)["inputs"]):
        return {"status": "excluded", "revision": 0}
    log = events(conn, "dataset/" + key)
    if not log:
        return {"status": "draft", "revision": 0}
    return {
        "status": "approved" if log[0].action == "approve" else "retired",
        "revision": log[0].revision,
    }


def decide(conn, key, body: Action):
    get(conn, "dataset", key)
    previous = dataset_status(conn, key)
    if previous["status"] in ("retired", "excluded") or (
        previous["status"] == "approved" and body.action == "approve"
    ):
        raise HTTPException(409, "새 판본을 발행해 주세요.")
    if body.action == "approve":
        splits.guard(conn)
    append(conn, "dataset/" + key, body.revision, key, body.action)
    return dataset_status(conn, key)


def resolve(conn, ref):
    if len(ref) == 64:
        return ref
    rows = events(conn, "alias/" + ref)
    if not rows:
        raise HTTPException(404, "프롬프트 별칭이 없습니다.")
    return rows[0].object_id


def pin(conn, prompt_ref, dataset_id, case_id):
    key = resolve(conn, prompt_ref)
    template = get(conn, "prompt", key)
    ds = get(conn, "dataset", dataset_id)
    if dataset_status(conn, dataset_id)["status"] != "approved":
        raise HTTPException(409, "사용 확인을 마친 개발 데이터 판본이 필요합니다.")
    splits.guard(conn)
    texts = render(template, ds, case_id)
    return {
        "prompt_id": key,
        "dataset_id": dataset_id,
        "case_id": case_id,
        "texts": texts,
        "render_hash": digest(texts),
    }


def index(conn):
    obj = db.registry_objects
    query = (
        store.selected(obj)
        .where(obj.c.kind.in_(("prompt", "dataset")))
        .order_by(obj.c.created_ns.desc())
    )
    prompts = []
    datasets = []
    for row in conn.execute(query):
        body = checked(row)
        if row.kind == "prompt":
            prompts.append(dict(id=row.id, **body))
        else:
            datasets.append(
                dict(
                    id=row.id,
                    **dataset_status(conn, row.id),
                    **{
                        k: body[k]
                        for k in (
                            "parent",
                            "input_hash",
                            "label_hash",
                            "review_id",
                            "split",
                            "source",
                        )
                    },
                    cases=[c["id"] for c in body["inputs"]],
                    families=[c["family"] for c in body["inputs"]],
                )
            )
    table = db.registry_events
    history = conn.execute(
        store.selected(table)
        .where(table.c.action == "move")
        .order_by(table.c.revision.desc(), table.c.created_ns.desc())
    )
    return dict(
        prompts=prompts,
        datasets=datasets,
        aliases=[
            dict(name=row.stream.split("/", 1)[1], revision=row.revision, prompt_id=row.object_id)
            for row in history
        ],
        default_template=DEFAULT,
    )
