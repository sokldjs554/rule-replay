"""Generate a temporary synthetic packet for browser tests, without using private files."""

import sys
from pathlib import Path
from zipfile import ZipFile

from rule_replay import db, store
from rule_replay.holdout import freeze, offline, packet


def generate(directory):
    def matcher(items, known):
        return [packet.Match(case_id=row.case.id, other="R10", cosine=0.8) for row in items]

    engine = db.make_engine("sqlite://")
    db.metadata.create_all(engine)
    with engine.begin() as conn:
        store.seed(conn)
        batch = packet.build(conn, packet.generate(122), matcher)
        packet.write(directory / "packet.json", batch.model_dump(mode="json"))
        packet.write(directory / "a.json", {"draft": packet.register(conn, batch)})
        files = offline.publish(conn, directory)
    for name in ("Rule-Replay-A", "Rule-Replay-B"):
        with ZipFile(files / (name + ".zip")) as archive:
            archive.extract(name + ".html", directory)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    if len(sys.argv) == 2:
        generate(root)
    else:
        p = packet.Packet.model_validate_json((root / "packet.json").read_bytes())
        sheets = [
            freeze.Sheet.model_validate_json((root / f"{s}.json").read_bytes()) for s in "ab"
        ]
        assert freeze.reconcile(p, *sheets, None)[1] == 0
