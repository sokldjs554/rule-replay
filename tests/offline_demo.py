"""Generate a temporary synthetic packet for browser tests, without using private files."""

import sys
from pathlib import Path
from zipfile import ZipFile

from rule_replay import db, store
from rule_replay.holdout import followup, freeze, offline, packet


def generate(directory, extra=False):
    def matcher(items, known):
        return [packet.Match(case_id=row.case.id, other="R10", cosine=0.8) for row in items]

    engine = db.make_engine("sqlite://")
    db.metadata.create_all(engine)
    with engine.begin() as conn:
        store.seed(conn)
        batch = packet.build(conn, packet.generate(122), matcher)
        packet.write(directory / "packet.json", batch.model_dump(mode="json"))
        packet.write(directory / "a.json", {"draft": packet.register(conn, batch)})
        names = ("Rule-Replay-A", "Rule-Replay-B")
        if extra:
            source = packet.register(conn, batch)
            for seat in "ab":
                votes = {}
                for i, row in enumerate(batch.inputs):
                    votes[row.case.id] = freeze.Vote(
                        old="거절" if i == 9 and seat == "a" else "승인",
                        new="검토" if i == 1 and seat == "b" else "승인",
                        neighbor="uncertain" if i in (1, 4, 10) and seat == "a" else "independent",
                        clause="standard",
                        basis="합성 테스트 판정",
                    )
                sheet = freeze.Sheet(
                    draft=source, seat=seat, reviewer="fixture-" + seat, votes=votes
                )
                (directory / f"{seat}.json").write_text(sheet.model_dump_json(), encoding="utf8")
            files = offline.publish_followup(conn, directory)
            names = ("Rule-Replay-Compare-A", "Rule-Replay-Arbiter")
        else:
            files = offline.publish(conn, directory)
    for name in names:
        with ZipFile(files / (name + ".zip")) as archive:
            archive.extract(name + ".html", directory)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    if len(sys.argv) == 2 or sys.argv[2] == "extra":
        generate(root, len(sys.argv) > 2)
    else:
        p = packet.Packet.model_validate_json((root / "packet.json").read_bytes())
        sheets = [
            freeze.Sheet.model_validate_json((root / f"{s}.json").read_bytes()) for s in "ab"
        ]
        if sys.argv[2] == "check-extra":
            note = followup.Clarification.model_validate_json(
                (root / "clarify-a.json").read_bytes()
            )
            results = followup.Decisions.model_validate_json(
                (root / "decisions.json").read_bytes()
            )
            assert followup.status(*sheets, [note])["insufficient_evidence"] == 1
            assert set(followup.resolve(*sheets, results)) == {p.inputs[i].case.id for i in (1, 9)}
        else:
            assert freeze.reconcile(p, *sheets, None)[1] == 0
