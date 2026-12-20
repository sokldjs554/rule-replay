import json
import sys
from dataclasses import replace
from zipfile import ZipFile

import pytest

from rule_replay.holdout import trace_pool
from rule_replay.holdout import trace_review as review
from rule_replay.holdout.trace_review import ReviewedPair


def packet(page):
    return json.JSONDecoder().raw_decode(page.split("const packet = ", 1)[1])[0]


def fake_files(root, data):
    files = []
    for seat in review.SEATS:
        page = packet(review.render(data, seat))
        answers = [
            dict(
                key=row["key"],
                vote="same" if row["first"] == row["second"] else "unsure",
                reason="공개 테스트 응답",
            )
            for row in reversed(page["cases"])
        ]
        path = root / f"{seat}.json"
        path.write_text(json.dumps(dict(form=page["form"], seat=seat, answers=answers)))
        files.append(path)
    return tuple(files)


def test_public_round_and_join_by_key(tmp_path):
    data = review.load()
    a, b = fake_files(tmp_path, data)
    expected = []
    for p in data.pairs:
        vote = "same" if p.total == 2 * p.common else "unsure"
        expected.append(ReviewedPair(p.left, p.right, vote, vote))
    assert review.read_votes(data, (b, a)) == tuple(expected)
    assert review.read_votes(data, (a, b)) == tuple(expected)
    with pytest.raises(ValueError):
        review.read_votes(data, (a, a))
    with pytest.raises(ValueError):
        review.read_votes(replace(data, source="new"), (a, b))


@pytest.mark.parametrize(
    "change",
    [
        "missing",
        "duplicate",
        "extra",
        "other_key",
        "other_seat",
        "form",
        "unknown",
        "blank",
        "long",
        "extra_field",
        "broken",
    ],
)
def test_refuse_bad_ballot(tmp_path, change):
    data = review.load()
    a, b = fake_files(tmp_path, data)
    raw = json.loads(a.read_bytes())
    rows = raw["answers"]
    match change:
        case "missing":
            rows.pop()
        case "duplicate":
            rows[1] = rows[0]
        case "extra":
            rows.append(rows[0])
        case "other_key":
            rows[0]["key"] = json.loads(b.read_bytes())["answers"][0]["key"]
        case "other_seat":
            raw["seat"] = "B"
        case "form":
            raw["form"] = "stale"
        case "unknown":
            rows[0]["vote"] = "agree"
        case "blank":
            rows[0]["reason"] = "  "
        case "long":
            rows[0]["reason"] = "가" * 401
        case "extra_field":
            raw["split"] = "locked"
    a.write_text("{" if change == "broken" else json.dumps(raw))
    with pytest.raises(ValueError):
        review.read_votes(data, (a, b))


def test_private_forms_reproduce_without_identifiers_or_scores(tmp_path):
    folder = tmp_path / "draft"
    folder.mkdir()
    draft = trace_pool.generate("0" * 32)
    path = folder / "draft.json"
    path.write_text(draft.model_dump_json())
    original = path.read_bytes()
    data = review.load(folder)
    out = tmp_path / "forms"
    review.prepare(data, out)
    with pytest.raises(FileExistsError):
        review.prepare(data, out)
    keys = []
    for seat in review.SEATS:
        page = (out / f"Rule-Replay-Trace-{seat}.html").read_text()
        assert page == review.render(review.load(folder), seat)
        with ZipFile(out / f"Rule-Replay-Trace-{seat}.zip") as archive:
            assert archive.namelist() == [f"Rule-Replay-Trace-{seat}.html"]
            assert archive.read(archive.namelist()[0]) == page.encode()
        assert all(t.id not in page and t.family not in page for t in data.rows)
        assert draft.seed not in page and data.source not in page
        parsed = packet(page)
        assert set(parsed) == {"scope", "seat", "form", "cases"}
        assert parsed["scope"] == "private"
        assert len(parsed["cases"]) == len(data.pairs)
        assert all(set(row) == {"first", "second", "domain", "key"} for row in parsed["cases"])
        keys.append({row["key"] for row in parsed["cases"]})
    assert not keys[0] & keys[1]
    assert path.read_bytes() == original
    with pytest.raises(ValueError):
        review.read_votes(data, fake_files(tmp_path, review.load()))
    (folder / "overlap-90.json").write_text("{}")
    with pytest.raises(ValueError):
        review.load(folder)


def test_empty_queue_has_no_forms(tmp_path):
    empty = replace(review.load(), pairs=())
    with pytest.raises(ValueError):
        review.prepare(empty, tmp_path / "forms")
    assert not (tmp_path / "forms").exists()
    with pytest.raises(ValueError):
        review.read_votes(empty, (tmp_path / "a", tmp_path / "b"))


def test_cli_prints_no_answers(monkeypatch, capsys, tmp_path):
    a, b = fake_files(tmp_path, review.load())
    monkeypatch.setattr(sys, "argv", ["trace_review", "check", str(a), str(b)])
    review.main()
    output = capsys.readouterr().out
    assert "6 쌍" in output and "공개 테스트 응답" not in output
    assert "독립성 판정 및 배포 근거에서 제외" in output


@pytest.mark.parametrize("a", ["same", "different", "unsure"])
@pytest.mark.parametrize("b", ["same", "different", "unsure"])
def test_public_review_scenarios(client, a, b):
    response = client.get("/v1/experiments/trace-review", params={"a": a, "b": b})
    assert response.status_code == 200
    data = response.json()
    assert data["scope"] == "public-exercise" and not data["release_evidence"]
    assert len(data["rows"]) == 6
    assert data["rows"][2] == dict(left="A", right="C", a=a, b=b)
    decision = a if a == b and a != "unsure" else "pending"
    assert data["decisions"] == ["same", "same", decision, "pending", "same", "different"]
    assert data["blocks"] == [
        dict(members=["A", "B", "C"], reason="conflict" if decision == "different" else decision),
        dict(members=["D"], reason="pending"),
        dict(members=["E"], reason="pending"),
        dict(members=["F", "G"], reason="same"),
    ]


def test_api_only_has_fictional_input(client, monkeypatch):
    def no_files(*args):
        pytest.fail("Private draft access")

    monkeypatch.setattr(trace_pool, "check", no_files)
    url = "/v1/experiments/trace-review"
    assert client.get(url + "?a=unknown").status_code == 422
    assert client.get(url + "?b=pending").status_code == 422
    assert client.get(url + "?draft=private&left=secret").json() == client.get(url).json()
    assert client.post(url, json={"files": ["A", "B"]}).status_code == 405


def test_resolve_records_only_validated_private_decisions(tmp_path, capsys, monkeypatch):
    folder = tmp_path / "draft"
    folder.mkdir()
    original = trace_pool.generate("0" * 32).model_dump_json()
    (folder / "draft.json").write_text(original)
    data = review.load(folder)
    assert data.pairs
    queue = (folder / "overlap-90.json").read_bytes()
    a, b = fake_files(tmp_path, data)
    record = folder / "trace-resolution.json"
    with pytest.raises(ValueError):
        review.resolve(data, (a, a), folder)
    assert not record.exists()
    monkeypatch.setattr(
        sys, "argv", ["trace_review", "resolve", str(b), str(a), "--draft", str(folder)]
    )
    review.main()
    text = capsys.readouterr().out
    assert "로컬 판정 기록 확인" in text and "모순" in text
    assert all(t.id not in text for t in data.rows)
    saved = record.read_text()
    result = json.loads(saved)
    assert result["draft_hash"] == data.source and not result["release_evidence"]
    assert len(result["pairs"]) == len(data.pairs)
    assert all(p["decision"] == "pending" for p in result["pairs"])
    members = sorted({i for p in data.pairs for i in (p.left, p.right)})
    assert result["blocks"] == [dict(members=[i], reason="pending") for i in members]
    assert "공개 테스트 응답" not in saved + text and "tokens" not in saved
    raw = json.loads(a.read_bytes())
    raw["answers"].reverse()
    a.write_text(json.dumps(raw))
    review.resolve(data, (a, b), folder)
    raw["answers"][0]["reason"] = "추가 정보"
    a.write_text(json.dumps(raw))
    with pytest.raises(ValueError, match="기존 판정"):
        review.resolve(data, (a, b), folder)
    assert record.read_text() == saved
    assert (folder / "draft.json").read_text() == original
    assert (folder / "overlap-90.json").read_bytes() == queue


def test_public_resolve_never_writes_record(tmp_path, capsys):
    data = review.load()
    review.resolve(data, fake_files(tmp_path, data), tmp_path)
    assert not (tmp_path / "trace-resolution.json").exists()
    assert "쌍별 판정 · 동일 2 · 다름 0 · 보류 4" in capsys.readouterr().out
