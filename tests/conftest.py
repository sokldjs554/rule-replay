import pytest
from fastapi.testclient import TestClient

from rule_replay.api import create_app
from rule_replay.db import make_engine, metadata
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
