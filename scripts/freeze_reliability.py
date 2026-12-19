"""Rebuild the fixed synthetic traces in a disposable database, without any grades."""

import argparse
import json
from pathlib import Path

from rule_replay import db, store
from rule_replay.compare.replay import execute
from rule_replay.compare.sandbox import SimulationRequest
from rule_replay.policy.document import digest

PLAN = (
    ("R10", "none"),
    ("R10", "reject"),
    ("R05", "none"),
    ("R05", "missing"),
    ("R05", "duplicate"),
    ("R05", "withdrawn"),
    ("R05", "false_refund"),
    ("R05", "unavailable"),
    ("R15", "none"),
    ("F72", "wrong_clause"),
)


def freeze():
    engine = db.make_engine("sqlite:///:memory:")
    try:
        db.metadata.create_all(engine)
        with engine.begin() as conn:
            store.seed(conn)
            rows = []
            for case, fault in PLAN:
                result = execute(conn, SimulationRequest(case_id=case, fault=fault))
                rows.append(result.record.model_dump(mode="json"))
        return dict(digest=digest(rows), records=rows)
    finally:
        engine.dispose()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", required=True, type=Path)
    args = cli.parse_args()
    data = freeze()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(data["digest"])
