"""Tests use synthetic fixtures only. No real ballots, prompts or network."""

import json
from collections import Counter
from datetime import date
from zipfile import ZipFile

import pytest
from fastapi import HTTPException

from rule_replay.holdout import freeze, offline, packet
from rule_replay.holdout import transition_round as rounds
from rule_replay.policy.document import digest


def test_dates_and_strata_are_reproducible_without_answers():
    effective = date(2026, 12, 1)
    previous = [row.case for row in packet.generate(142)]
    items = rounds.generate(648, effective, previous)
    assert items == rounds.generate(648, effective, previous)
    assert len({i.case.family for i in items}) == len({i.case.title for i in items}) == 40
    assert {i.case.title for i in items}.isdisjoint(packet.ITEMS)
    dates = {rounds.dates(i.case) for i in items}
    assert len(dates) == 40
    assert dates.isdisjoint(rounds.dates(c) for c in previous)
    counts = Counter()
    for row in items:
        order, request = rounds.dates(row.case)
        assert request >= effective and order.strftime("%m월 %d일") in row.case.question
        days = (request - order).days
        group = (
            "control"
            if order >= effective
            else "short"
            if days <= 7
            else "mid"
            if days <= 14
            else "long"
        )
        counts[row.split, group] += 1
    assert [
        counts[name, g]
        for name in ("calibration", "locked")
        for g in ("short", "mid", "long", "control")
    ] == [4, 4, 4, 3, 7, 6, 7, 5]


def test_avoid_resampling_if_all_eligible_dates_used():
    old = [i.case for i in packet.generate(31)]
    with pytest.raises(ValueError, match="Not enough"):
        rounds.generate(
            12,
            date(2026, 12, 1),
            old
            + [
                item.case
                for seed in range(20)
                for item in rounds.generate(seed, date(2026, 12, 1), old)
            ],
        )


@pytest.fixture
def history(engine, draft, tmp_path):
    prior = tmp_path / "first"
    prior.mkdir()
    data = draft[0].model_dump(mode="json")
    assert "plan" not in data
    packet.write(prior / "packet.json", data)
    with engine.begin() as conn:
        freeze.freeze(conn, *draft)
    return prior


def test_no_ballots_in_forms_and_no_conversion_to_baseline(engine, history, draft, tmp_path):
    previous = draft[0].inputs[0].case

    def match(items, known):
        assert known[previous.id] == previous.question
        return [packet.Match(case_id=i.case.id, other=previous.id, cosine=0.9) for i in items]

    output = tmp_path / "second"
    with engine.begin() as conn:
        data = rounds.prepare(conn, [history], match)
        assert data.plan.previous_sources == [digest(draft[0].model_dump(mode="json"))]
        assert data.plan.neighbors == [previous]
        assert data.plan.predictor == rounds.predictor_digest()
        metadata = packet.write_packet(conn, output, data)
        folder = offline.publish(conn, output)
        for role in ("A", "B"):
            with ZipFile(folder / f"Rule-Replay-{role}.zip") as archive:
                html = archive.read(f"Rule-Replay-{role}.html").decode()
            payload = json.loads(
                html.split('id="packet"')[1].split(">", 1)[1].split("</script>")[0]
            )
            assert payload["seat"] == role.lower()
            assert len(payload["cases"]) == 40
            assert all(
                row["neighbor"] == previous.question and row["comparison_dates"]
                for row in payload["cases"]
            )
            assert not any(
                word in str(payload)
                for word in (
                    "calibration",
                    "locked",
                    "predictor",
                    "candidate",
                    "baseline",
                    "votes",
                    "cosine",
                )
            )
        sheet = draft[1].model_copy(update={"draft": metadata["draft"]})
        with pytest.raises(ValueError, match="Paired experiments"):
            freeze.freeze(conn, data, sheet, draft[2])
        with pytest.raises(ValueError, match="Packet changed"):
            freeze.check_packet(conn, data.model_copy(update={"plan": None}), metadata["draft"])
        with pytest.raises(HTTPException) as error:
            packet.register(conn, rounds.prepare(conn, [history], match))
        assert error.value.status_code == 409


def test_require_all_registered_source_packets(engine, history):
    with engine.connect() as conn:
        with pytest.raises(ValueError, match="every frozen"):
            rounds.history(conn, [])
        with pytest.raises(ValueError, match="Duplicate"):
            rounds.history(conn, [history, history])
        path = history / "packet.json"
        data = json.loads(path.read_bytes())
        data["inputs"][0]["case"]["question"] = "edited"
        path.write_text(json.dumps(data), encoding="utf8")
        with pytest.raises(ValueError, match="every frozen"):
            rounds.history(conn, [history])


@pytest.mark.parametrize("field", ["family", "id", "question", "dates"])
def test_even_same_split_may_not_reuse_a_past_order(engine, history, draft, monkeypatch, field):
    first = draft[0].inputs[0]
    with engine.connect() as conn:
        known = packet.reference_cases(conn)
    items = rounds.generate(904, date(2026, 12, 1), [x.case for x in draft[0].inputs] + known)
    index = next(i for i, row in enumerate(items) if row.split == first.split)
    keys = ("purchase", "receipt", "requested") if field == "dates" else (field,)
    updates = {key: getattr(first.case, key) for key in keys}
    if field == "question":
        updates[field] = "  " + updates[field] + "  "
    items[index] = items[index].model_copy(
        update={"case": items[index].case.model_copy(update=updates)}
    )
    monkeypatch.setattr(rounds, "generate", lambda *args: items)
    with engine.connect() as conn, pytest.raises(ValueError, match="Reused"):
        rounds.prepare(conn, [history], None)
