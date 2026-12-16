"""Build blank, self-contained review forms from a registered private packet."""

import argparse
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from rule_replay import db, store
from rule_replay.holdout import freeze, packet
from rule_replay.models import KST
from rule_replay.registry.storage import events


def prepare(conn, directory: Path):
    data = packet.Packet.model_validate_json((directory / "packet.json").read_bytes())
    draft = json.loads((directory / "a.json").read_bytes())["draft"]
    freeze.check_packet(conn, data, draft)
    if events(conn, "holdout/" + draft):
        raise ValueError("This round has already been frozen")
    ws = store.workspace(conn)
    if data.policies != [
        d.model_dump(mode="json") for d in (ws.comparison.before, ws.comparison.after)
    ]:
        raise ValueError("Policy changed after registration")

    # Resolve neighbor text from the registered IDs. Never import comments or previous votes.
    questions = packet.references(conn) | {row.case.id: row.case.question for row in data.inputs}
    neighbors = {match.case_id: questions[match.other] for match in data.matches}
    cases = []
    for row in data.inputs:
        c = row.case
        cases.append(
            {
                "id": c.id,
                "title": c.title,
                "question": c.question,
                "times": [
                    t.astimezone(KST).strftime("%Y.%m.%d %H:%M")
                    for t in (c.purchase, c.receipt, c.requested)
                ],
                "neighbor": neighbors[c.id],
            }
        )
    policies = []
    for doc in data.policies:
        policy = doc["policy"]
        clause = next(c for c in doc["clauses"] if c["key"] == "standard")
        policies.append(
            {
                "version": policy["version"],
                "effective": policy["effective_from"],
                "transition": policy["transition"],
                "quote": clause["quote"].removeprefix("[standard] "),
            }
        )
    return {"draft": draft, "cases": cases, "policies": policies}


def render(content, seat):
    if seat not in ("a", "b"):
        raise ValueError("Unknown reviewer seat")
    root = Path(__file__).with_name("form")
    html = (root / "review.html").read_text(encoding="utf-8")
    for name in ("review.css", "review.js"):
        html = html.replace("/* " + name + " */", (root / name).read_text(encoding="utf-8"))
    payload = json.dumps({**content, "seat": seat}, ensure_ascii=False).replace("<", r"\u003c")
    return html.replace("<!-- packet -->", payload)


def publish(conn, directory: Path):
    content = prepare(conn, directory)
    output = directory / "offline"
    output.mkdir(mode=0o700)
    for seat in ("a", "b"):
        name = "Rule-Replay-" + seat.upper()
        with ZipFile(output / (name + ".zip"), "x", ZIP_DEFLATED) as archive:
            archive.writestr(name + ".html", render(content, seat))
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    with db.make_engine().connect() as conn:
        print(publish(conn, args.directory))
