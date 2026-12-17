"""Build blank, self-contained review forms from a registered private packet."""

import argparse
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from rule_replay import db, store
from rule_replay.holdout import followup, freeze, packet
from rule_replay.models import KST
from rule_replay.registry.storage import events


def prepare(conn, directory: Path):
    data = packet.Packet.model_validate_json((directory / "packet.json").read_bytes())
    draft = json.loads((directory / "a.json").read_bytes())["draft"]
    freeze.check_packet(conn, data, draft)
    if events(conn, "holdout/" + draft) or events(conn, "paired/" + draft):
        raise ValueError("This round has already been frozen")
    ws = store.workspace(conn)
    if data.policies != [
        d.model_dump(mode="json") for d in (ws.comparison.before, ws.comparison.after)
    ]:
        raise ValueError("Policy changed after registration")

    # Resolve neighbor text from the registered IDs. Never import comments or previous votes.
    questions = packet.references(conn) | {row.case.id: row.case.question for row in data.inputs}
    originals = {c.id: c for c in packet.reference_cases(conn)} | {
        x.case.id: x.case for x in data.inputs
    }
    if data.plan:
        originals.update({c.id: c for c in data.plan.neighbors})
        questions.update({c.id: c.question for c in data.plan.neighbors})
    neighbors = {match.case_id: match.other for match in data.matches}

    def dates(case):
        if case is None:
            return None
        return [t.astimezone(KST).date().isoformat() for t in (case.purchase, case.requested)]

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
                "neighbor": questions[neighbors[c.id]],
                "comparison_dates": dates(originals.get(neighbors[c.id])),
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
    if seat not in ("a", "b") and not (seat == "arbiter" and content.get("task") == "decisions"):
        raise ValueError("Unknown reviewer seat")
    root = Path(__file__).with_name("form")
    html = (root / "review.html").read_text(encoding="utf-8")
    for name in ("review.css", "review.js"):
        html = html.replace("/* " + name + " */", (root / name).read_text(encoding="utf-8"))
    payload = json.dumps({**content, "seat": seat}, ensure_ascii=False).replace("<", r"\u003c")
    return html.replace("<!-- packet -->", payload)


def write_form(output: Path, name: str, content, seat: str):
    with ZipFile(output / (name + ".zip"), "x", ZIP_DEFLATED) as archive:
        archive.writestr(name + ".html", render(content, seat))


def publish(conn, directory: Path):
    content = prepare(conn, directory)
    output = directory / "offline"
    output.mkdir(mode=0o700)
    for seat in ("a", "b"):
        write_form(output, "Rule-Replay-" + seat.upper(), content, seat)
    return output


def publish_followup(conn, directory: Path):
    content = prepare(conn, directory)
    data = packet.Packet.model_validate_json((directory / "packet.json").read_bytes())
    a, b = (freeze.Sheet.model_validate_json((directory / f"{s}.json").read_bytes()) for s in "ab")
    freeze.validate_pair(data, a, b)
    freeze.check_packet(conn, data, a.draft)
    if content["draft"] != a.draft:
        raise ValueError("Packet changed during export")
    output = directory / "follow-up"
    output.mkdir(mode=0o700)
    # Only the questions and original row numbers are needed to clarify the relationship.
    for sheet in (a, b):
        keys = followup.flagged(sheet)
        if not keys:
            continue
        cases = [
            {
                "id": c["id"],
                "number": i,
                "question": c["question"],
                "neighbor": c["neighbor"],
                "dates": [c["times"][j][:10].replace(".", "-") for j in (0, 2)],
                "comparison_dates": c["comparison_dates"],
            }
            for i, c in enumerate(content["cases"], 1)
            if c["id"] in keys
        ]
        form = {
            "draft": sheet.draft,
            "source": followup.fingerprint(sheet),
            "task": "clarify",
            "cases": cases,
            "policies": [],
        }
        write_form(output, "Rule-Replay-Compare-" + sheet.seat.upper(), form, sheet.seat)
    fields = followup.disputes(a, b)
    if fields:
        cases = [
            {**c, "number": i, "fields": fields[c["id"]]}
            for i, c in enumerate(content["cases"], 1)
            if c["id"] in fields
        ]
        form = {
            **content,
            "cases": cases,
            "task": "decisions",
            "source": followup.assignment(a, b),
        }
        write_form(output, "Rule-Replay-Arbiter", form, "arbiter")
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--follow-up",
        action="store_true",
        help="Package only flagged comparisons and disputed policy fields",
    )
    args = parser.parse_args()
    with db.make_engine().connect() as conn:
        publish_forms = publish_followup if args.follow_up else publish
        print(publish_forms(conn, args.directory))
