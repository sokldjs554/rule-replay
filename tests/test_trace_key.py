"""Synthetic fixtures only. Never read the operator's private ballots or labels."""

import json
from zipfile import ZipFile

import pytest

from rule_replay.holdout import trace_key as key
from rule_replay.holdout import trace_pool, trace_review, trace_split


@pytest.fixture(scope="module")
def public_inputs():
    return trace_pool.references()


@pytest.fixture(autouse=True)
def fixed_public_inputs(public_inputs, monkeypatch):
    monkeypatch.setattr(trace_pool, "references", lambda: public_inputs)
    monkeypatch.setattr(key.traces, "references", lambda: public_inputs)


def reviewed(root, choice="different"):
    draft = trace_pool.generate("0" * 32)
    (root / "draft.json").write_text(draft.model_dump_json())
    data = trace_review.load(root)
    assert data.pairs
    files = []
    for seat in ("A", "B"):
        packet = trace_review._payload(data, seat)
        raw = {
            "seat": seat,
            "form": packet["form"],
            "answers": [
                dict(key=item["key"], vote=choice, reason="synthetic") for item in packet["cases"]
            ],
        }
        path = root / f"trace-votes-{seat.lower()}.json"
        path.write_text(json.dumps(raw))
        files.append(path)
    trace_review.resolve(data, tuple(files), root)
    return draft


def answers(root, batch):
    files = []
    for seat in ("A", "B"):
        packet = key.payload(batch, seat)
        items = []
        for case in reversed(packet["cases"]):
            if case["domain"] == "travel":
                items.append(dict(key=case["key"], trip="unknown" if seat == "A" else None))
            else:
                indices = [e["seq"] for e in case["events"] if e["kind"] in key.ACTIONS]
                items.append(
                    dict(
                        key=case["key"],
                        uses=list(reversed(indices)) if seat == "A" else [],
                        erasure="verified",
                    )
                )
        path = root / f"key-{seat}.json"
        path.write_text(
            json.dumps(
                dict(seat=seat, form=packet["form"], protocol=packet["protocol"], answers=items)
            )
        )
        files.append(path)
    return tuple(files)


def test_seal_reconstructs_all_assignments_and_preserves_inputs(tmp_path):
    draft = reviewed(tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    with pytest.raises(FileNotFoundError):
        key.load(tmp_path)
    source, again = trace_split.checked(tmp_path, seal=True)
    assert again == draft
    assert (source, draft) == trace_split.checked(tmp_path, seal=True)
    assert all(p.read_bytes() == v for p, v in before.items())
    report = json.loads((tmp_path / trace_split.MANIFEST).read_bytes())
    assert not report["release_evidence"] and report["reviewed_pairs"] > 0
    assert {(a["id"], a["split"], a["family"]) for a in report["assignments"]} == {
        (c.id, c.split, c.family) for c in draft.candidates
    }
    batch = key.load(tmp_path)
    out = tmp_path / "forms"
    key.prepare(batch, out)
    with pytest.raises(FileExistsError):
        key.prepare(batch, out)
    keys = []
    for seat in ("A", "B"):
        name = f"Rule-Replay-Key-{seat}"
        with ZipFile(out / (name + ".zip")) as z:
            assert z.namelist() == [name + ".html"]
            page = z.read(name + ".html").decode()
        packet = json.JSONDecoder().raw_decode(page.split("const packet = ", 1)[1])[0]
        assert len(packet["cases"]) == 55
        assert not any(
            s in page
            for s in [
                source,
                draft.seed,
                "calibration",
                '"locked"',
                *[c.id for c in draft.candidates],
            ]
        )
        for row in packet["cases"]:
            assert set(row) == (
                {"key", "domain", "tokens"}
                if row["domain"] == "travel"
                else {"key", "domain", "events", "proof"}
            )
        keys.append({c["key"] for c in packet["cases"]})
    assert not keys[0] & keys[1]
    files = answers(tmp_path, batch)
    rows = key.read(batch, files[::-1])
    assert len(rows) == 85 and rows == key.read(batch, files)
    assert sum(r.field == "trip" and r.a == "unknown" and r.b is None for r in rows) == 25
    assert sum(r.field == "uses" and r.a == r.eligible and r.b == () for r in rows) == 30
    with pytest.raises(ValueError):
        key.read(key.load(), files)


@pytest.mark.parametrize("choice", ["same", "unsure"])
def test_unresolved_blocks_forbid_seal(tmp_path, choice):
    reviewed(tmp_path, choice)
    with pytest.raises(ValueError, match="동일 사례"):
        trace_split.checked(tmp_path, seal=True)
    assert not (tmp_path / trace_split.MANIFEST).exists()


@pytest.mark.parametrize(
    "name",
    [
        "draft.json",
        "overlap-90.json",
        "trace-resolution.json",
        "trace-votes-a.json",
        trace_split.MANIFEST,
    ],
)
def test_stale_evidence_never_rewritten(tmp_path, name):
    reviewed(tmp_path)
    trace_split.checked(tmp_path, seal=True)
    p = tmp_path / name
    p.write_text("{}")
    with pytest.raises(ValueError):
        trace_split.checked(tmp_path, seal=True)
    assert p.read_text() == "{}"


def test_missing_queue_not_regenerated(tmp_path):
    reviewed(tmp_path)
    p = tmp_path / "overlap-90.json"
    p.rename(tmp_path / "saved.json")
    with pytest.raises(FileNotFoundError):
        trace_split.checked(tmp_path, seal=True)
    assert not p.exists()


def test_seal_without_near_matches_needs_no_fictitious_votes(tmp_path):
    draft = trace_pool.generate("0" * 31 + "9")
    assert not trace_pool.expected_queue(draft).pairs
    (tmp_path / "draft.json").write_text(draft.model_dump_json())
    trace_pool.audit(tmp_path)
    trace_split.checked(tmp_path, seal=True)
    assert not (tmp_path / "trace-resolution.json").exists()


@pytest.mark.parametrize(
    "bad",
    [
        "seat",
        "form",
        "duplicate",
        "missing",
        "foreign",
        "invalid",
        "wrong_domain",
        "bool",
        "repeat",
        "not_use",
        "missing_field",
        "extra_field",
        "backup",
    ],
)
def test_incomplete_or_invalid_sheets_are_rejected(tmp_path, bad):
    batch = key.load()
    a, b = answers(tmp_path, batch)
    raw = json.loads(a.read_bytes())
    rows = raw["answers"]
    travel = next(r for r in rows if "trip" in r)
    consent = next(r for r in rows if "uses" in r)
    match bad:
        case "seat":
            a = b
        case "form":
            raw["form"] = "old"
        case "duplicate":
            rows[1] = rows[0]
        case "missing":
            rows.pop()
        case "foreign":
            rows[0]["key"] = "other"
        case "invalid":
            travel["trip"] = "verified"
        case "wrong_domain":
            travel["key"], consent["key"] = consent["key"], travel["key"]
        case "bool":
            consent["uses"] = [True]
        case "repeat":
            consent["uses"] *= 2
        case "not_use":
            consent["uses"] = [1]
        case "missing_field":
            del consent["erasure"]
        case "extra_field":
            travel["score"] = 1
        case "backup":
            del raw["protocol"]
    if a != b:
        a.write_text(json.dumps(raw))
    with pytest.raises(ValueError):
        key.read(batch, (a, b))
