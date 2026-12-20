import json
import sys
from dataclasses import replace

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
