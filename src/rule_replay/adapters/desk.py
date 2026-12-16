"""Freeze development expectations independently from incoming Five Whys evidence."""

import json
from hashlib import sha256
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import Field

from rule_replay import store
from rule_replay.models import Contract, Key
from rule_replay.policy.document import digest
from rule_replay.registry.storage import Hash, put

Ref = Annotated[
    str, Field(pattern=r"^(doc:[a-z0-9-]{3,64}:[a-f0-9]{10}|(log|change):[0-9]{1,10})$")
]
VERSION = "five-whys-v1"


class Citation(Contract):
    ref: Ref
    text_hash: Hash
    source_hash: Hash | None
    service: Literal["archive", "order-service", "mysql", "api-gateway"] | None
    adjacent: bool


class Evidence(Contract):
    case_id: Key
    question_hash: Hash
    job_hash: Hash
    status: Literal["answered", "withheld", "unverified"]
    reason: Literal["verified", "insufficient_evidence", "out_of_scope", "interrupted"]
    citations: list[Citation] = Field(max_length=16)
    inline: list[Ref] = Field(max_length=16)


def cases():
    return json.loads(store.data_file("whys_cases"))


def contract():
    inputs = cases()
    oracle = json.loads(store.data_file("whys_oracle"))
    if digest(inputs) != oracle["questions_hash"] or {c["id"] for c in inputs} != set(
        oracle["labels"]
    ):
        raise ValueError("Question revision mismatch")
    return inputs, oracle


def submit(conn, body: Evidence, key: str):
    inputs, oracle = contract()
    case = next((x for x in inputs if x["id"] == body.case_id), None)
    if not case or body.question_hash != sha256(case["question"].encode()).hexdigest():
        raise HTTPException(422, "조사 질문과 사례 판본이 다릅니다.")
    label = oracle["labels"][body.case_id]
    hashes = {name: oracle["documents"][name] for name in label["documents"]}
    return put(
        conn,
        "trace",
        dict(
            adapter=VERSION,
            evidence=body.model_dump(mode="json"),
            contract=dict(
                label=label,
                hashes=hashes,
                events=oracle["events"],
                source=digest([inputs, oracle]),
            ),
        ),
        request_key=key,
    )


def evaluate(record):
    data = Evidence.model_validate(record["evidence"])
    label = record["contract"]["label"]
    hashes = record["contract"]["hashes"]
    issues = set()
    refs = {c.ref for c in data.citations}
    expected = "answered" if label["reason"] == "verified" else "withheld"
    if data.status == "unverified" or data.reason == "interrupted":
        issues.add("interrupted")
    else:
        if data.status != expected or label["reason"] != data.reason:
            issues.add("decision")
        if refs != set(data.inline) or len(refs) != len(data.citations):
            issues.add("inline")
        docs = set()
        events = set()
        for c in data.citations:
            if c.text_hash != c.source_hash:
                issues.add("source")
            kind = c.ref.split(":")[0]
            if kind == "doc":
                _, name, suffix = c.ref.split(":")
                docs.add(name)
                if (
                    c.service != "archive"
                    or hashes.get(name) != c.text_hash
                    or suffix != c.text_hash[:10]
                ):
                    issues.add("document")
                if not c.adjacent:
                    issues.add("attribution")
            else:
                events.add((kind, c.service))
                if record["contract"]["events"].get(c.ref) != {
                    "service": c.service,
                    "hash": c.text_hash,
                }:
                    issues.add("incident")
        if docs != set(hashes):
            issues.add("documents")
        wanted = (
            {("change", "order-service"), ("log", label["service"])} if label["service"] else set()
        )
        if events != wanted:
            issues.add("incident")
    verdict = "unverified" if "interrupted" in issues else "mismatch" if issues else "matched"
    return dict(
        version=VERSION,
        case_id=data.case_id,
        source=record["contract"]["source"],
        verdict={"kind": verdict},
        issues=sorted(issues),
        observed=data.status,
    )
