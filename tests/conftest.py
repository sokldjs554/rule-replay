import pytest
from fastapi.testclient import TestClient

from rule_replay.api import create_app
from rule_replay.db import make_engine, metadata
from rule_replay.holdout import freeze, packet
from rule_replay.store import seed


@pytest.fixture
def engine(tmp_path):
    database = make_engine(f"sqlite:///{tmp_path}/test.db")
    metadata.create_all(database)
    with database.begin() as conn:
        seed(conn)
    yield database
    database.dispose()


@pytest.fixture
def client(engine):
    with TestClient(create_app(engine)) as session:
        yield session


@pytest.fixture
def draft(engine):
    def matches(rows, known):
        return [packet.Match(case_id=x.case.id, other="R10", cosine=0.8) for x in rows]

    items = packet.generate(142)
    with engine.begin() as c:
        p = packet.build(c, items, matches)
        key = packet.register(c, p)
    # Test doubles only. No labels are written to the private reviewer directory.
    votes = {}
    for row in items:
        case = row.case
        age = (case.requested.date() - case.purchase.date()).days
        votes[case.id] = dict(
            old="승인" if age <= 7 else "거절",
            new="검토" if case.purchase.month == 11 else "거절" if age > 14 else "승인",
            clause="standard",
            basis="테스트용 합성 의견",
            neighbor="independent",
        )
    return p, *(
        freeze.Sheet(draft=key, seat=s, reviewer="fixture-" + s, votes=votes) for s in ("a", "b")
    )
