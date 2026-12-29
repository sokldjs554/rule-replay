"""Bootstrap the local synthetic workspace; workspace reads never write to the policy or label tables."""

import json
from importlib.resources import files

from sqlalchemy import Connection, select

from rule_replay import db, projects
from rule_replay.models import Document, Oracle, Policy, Scenario, Workspace
from rule_replay.policy.analysis import compare
from rule_replay.policy.document import digest, parse
from rule_replay.projects import current as project_id
from rule_replay.projects import project as project

PROJECT = projects.DEFAULT  # Source of the published single-project captures.
AGENT = "returns-agent"
DATASET = "returns-dev-01"
REVISION = "r1"


def data_file(name: str) -> str:
    return files("rule_replay").joinpath("data", name + ".json").read_text(encoding="utf8")


def fingerprint(scenarios: list[Scenario]) -> str:
    return digest([x.model_dump(mode="json") for x in scenarios])


def validate(before: Document, after: Document, scenarios: list[Scenario], oracle: Oracle):
    if (before.digest, after.digest, fingerprint(scenarios)) != (
        oracle.before_digest,
        oracle.after_digest,
        oracle.dataset_digest,
    ):
        raise ValueError("정답표와 정책 또는 사례 버전 불일치")
    ids = [c.id for c in scenarios]
    labels = [item.case_id for item in oracle.labels]
    if len(set(ids)) != len(ids) or len(set(labels)) != len(labels):
        raise ValueError("중복 사례 또는 라벨")
    if set(labels) != {c.id for c in scenarios if c.intent == "return"}:
        raise ValueError("반품 사례와 정답표 범위 불일치")


def seed(conn: Connection, *, require_auth: bool = False):
    require_auth = require_auth or project_id() != PROJECT
    documents = [parse(Policy.model_validate_json(data_file(v))) for v in ("v7", "v8")]
    scenarios = [Scenario.model_validate(v) for v in json.loads(data_file("cases"))]
    oracle = Oracle.model_validate_json(data_file("oracle"))
    validate(*documents, scenarios, oracle)
    if any(doc.problems for doc in documents) or oracle.revision != REVISION:
        raise ValueError("검증되지 않은 시드 형식")
    if conn.scalar(select(db.projects.c.id).where(db.projects.c.id == project_id())):
        current = workspace(conn)
        if current.oracle.model_dump(exclude={"labels"}) != oracle.model_dump(
            exclude={"labels"}
        ) or {x.case_id: x for x in current.oracle.labels} != {
            x.case_id: x for x in oracle.labels
        }:
            raise ValueError("기존 데이터와 다른 버전입니다. 덮어쓰지 않습니다.")
        if require_auth:
            conn.execute(
                db.projects.update()
                .where(db.projects.c.id == project_id(), db.projects.c.require_auth.is_(False))
                .values(require_auth=True)
            )
        return "unchanged"
    conn.execute(db.projects.insert().values(id=project_id(), require_auth=require_auth))

    def put(table, **row):
        conn.execute(table.insert().values(project_id=project_id(), **row))

    put(db.agents, id=AGENT, adapter="synthetic")
    for doc in documents:
        p = doc.policy
        put(
            db.policies,
            version=p.version,
            digest=doc.digest,
            body=p.text,
            effective_from=p.effective_from,
            transition=p.transition,
        )
        for c in doc.clauses:
            put(db.clauses, version=p.version, key=c.key, source_line=c.line, terms=c.model_dump())
    put(db.datasets, id=DATASET, agent_id=AGENT, split="dev", digest=fingerprint(scenarios))
    for pos, case in enumerate(scenarios):
        put(
            db.cases,
            dataset_id=DATASET,
            id=case.id,
            family_id=case.family,
            position=pos,
            scenario=case.model_dump(mode="json"),
        )
    put(db.oracles, dataset_id=DATASET, **oracle.model_dump(exclude={"labels"}))
    for item in oracle.labels:
        put(
            db.expectations,
            dataset_id=DATASET,
            revision=oracle.revision,
            case_id=item.case_id,
            spec=item.model_dump(),
        )
    return "created"


def selected(table, **filters):
    return select(table).where(table.c.project_id == project_id()).filter_by(**filters)


def load_cases(conn: Connection) -> list[Scenario]:
    query = selected(db.cases, dataset_id=DATASET).order_by(db.cases.c.position)
    scenarios = [Scenario.model_validate(r.scenario) for r in conn.execute(query)]
    dataset = conn.execute(selected(db.datasets, id=DATASET, agent_id=AGENT)).one()
    if dataset.digest != fingerprint(scenarios):
        raise ValueError("사례 해시 불일치")
    return scenarios


def read_document(conn: Connection, version: str) -> Document:
    row = conn.execute(selected(db.policies, version=version)).one()
    doc = parse(
        Policy(
            version=row.version,
            effective_from=row.effective_from,
            transition=row.transition,
            text=row.body,
        )
    )
    stored = {r.key: r.terms for r in conn.execute(selected(db.clauses, version=version))}
    if doc.digest != row.digest or stored != {c.key: c.model_dump() for c in doc.clauses}:
        raise ValueError("정책 원본과 조항 불일치")
    return doc


def workspace(conn: Connection) -> Workspace:
    before, after = [read_document(conn, v) for v in ("v7", "v8")]
    scenarios = load_cases(conn)
    # Compute the reference graph before accessing any independent labels.
    comparison = compare(before, after, scenarios)
    keys = {"dataset_id": DATASET, "revision": REVISION}
    row = conn.execute(selected(db.oracles, **keys)).one()
    oracle = Oracle(
        revision=row.revision,
        status=row.status,
        before_digest=row.before_digest,
        after_digest=row.after_digest,
        dataset_digest=row.dataset_digest,
        labels=[
            r.spec
            for r in conn.execute(
                selected(db.expectations, **keys).order_by(db.expectations.c.case_id)
            )
        ],
    )
    validate(before, after, scenarios, oracle)
    return Workspace(
        agent=AGENT, dataset=DATASET, cases=scenarios, oracle=oracle, comparison=comparison
    )


if __name__ == "__main__":
    with db.make_engine().begin() as conn:
        keys = projects.keyring()
        for name in keys or (PROJECT,):
            with project(name):
                print(f"{name} / {DATASET} · {seed(conn, require_auth=keys is not None)}")
