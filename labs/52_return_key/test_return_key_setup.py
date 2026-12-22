"""Exercise the packet boundary using public synthetic orders and dummy reviewers."""

import json
from datetime import datetime, timedelta
from zipfile import ZipFile

import pytest

from rule_replay.holdout import return_key as key
from rule_replay.holdout import return_pool as pool
from rule_replay.models import KST


@pytest.fixture
def batch():
    t = datetime(2026, 12, 3, 23, 59, 59, tzinfo=KST)
    return key.Batch(
        "demo-source",
        tuple(
            pool.Order(
                id=f"fixture{i}",
                family="demo-family",
                product="fresh" if i % 2 else "general",
                question=f"반품 문의 {i} </script>",
                purchase=t,
                receipt=t + timedelta(hours=i),
                requested=t + timedelta(hours=49, seconds=1),
            )
            for i in range(4)
        ),
    )


def sheet(batch, seat):
    data = key.packet(batch, seat)
    return {k: data[k] for k in ("form", "seat", "protocol")} | {
        "kind": "final",
        "answers": [
            dict(key=k, v7="거절" if order.id == "fixture1" else None, v8="검토")
            for k, order in key.mapping(batch, seat).items()
        ],
    }


def write(path, d):
    path.write_text(json.dumps(d), encoding="utf-8-sig")
    return path


def test_separate_forms(batch):
    a, b = (key.packet(batch, s) for s in ("a", "b"))
    assert a["form"] != b["form"]
    assert not (key.mapping(batch, "a").keys() & key.mapping(batch, "b").keys())
    assert sorted(o["question"] for o in a["orders"]) == sorted(o["question"] for o in b["orders"])


@pytest.mark.parametrize("seat", ["a", "b"])
def test_safe_export(batch, seat, tmp_path):
    folder = tmp_path / "blind"
    key.export(batch, folder)
    name = f"Rule-Replay-52-{seat.upper()}"
    with ZipFile(folder / f"{name}.zip") as z:
        assert z.namelist() == [name + ".html"]
        html = z.read(z.namelist()[0]).decode()
    assert "fixture0" not in html and "demo-family" not in html and "demo-source" not in html
    assert html.count("</script>") == 2 and "default-src 'none'" in html
    assert "23:59:59" in html and "2026-12-01" in html and "2026-01-01" in html
    for row in key.packet(batch, seat)["orders"]:
        assert set(row) == {"key", "question", "product", "times"}
    with pytest.raises(FileExistsError):
        key.export(batch, folder)


def test_mapping_is_by_key_not_position(batch, tmp_path):
    a, b = sheet(batch, "a"), sheet(batch, "b")
    a["answers"].reverse()
    votes = key.paired_votes(batch, write(tmp_path / "1", a), write(tmp_path / "2", b))
    assert len(votes) == 8
    assert votes[2] == key.Vote("fixture1", "v7", "거절", "거절")
    assert votes[0] == key.Vote("fixture0", "v7", None, None)
    assert votes[1] == key.Vote("fixture0", "v8", "검토", "검토")


@pytest.mark.parametrize(
    "field,value",
    [
        ("form", "different"),
        ("seat", "b"),
        ("protocol", "old"),
        ("kind", "progress"),
        ("answers", []),
        ("name", "private-name"),
        ("extra", True),
    ],
)
def test_invalid_header(batch, tmp_path, field, value):
    data = sheet(batch, "a") | {field: value}
    with pytest.raises(ValueError, match="검토자 A") as err:
        key.read_sheet(batch, "a", write(tmp_path / "votes", data))
    assert "private-name" not in str(err.value)


@pytest.mark.parametrize(
    "change", ["missing", "duplicate", "foreign", "omit", "typo", "extra", "bool", "defer"]
)
def test_invalid_cell(batch, tmp_path, change):
    data = sheet(batch, "b")
    rows = data["answers"]
    if change == "missing":
        rows.pop()
    elif change == "duplicate":
        rows[1] = rows[0]
    elif change == "foreign":
        rows[1]["key"] = sheet(batch, "a")["answers"][0]["key"]
    elif change == "omit":
        del rows[0]["v7"]
    elif change == "extra":
        rows[0]["prediction"] = "승인"
    else:
        rows[0]["v8"] = {"bool": True, "typo": "검투", "defer": "보류"}[change]
    with pytest.raises(ValueError, match="검토자 B"):
        key.read_sheet(batch, "b", write(tmp_path / "votes", data))


def test_duplicate_json_key(batch, tmp_path):
    path = tmp_path / "votes"
    path.write_text('{"seat":"b",' + json.dumps(sheet(batch, "a"))[1:])
    with pytest.raises(ValueError, match="검토자 A"):
        key.read_sheet(batch, "a", path)


def test_changed_round(batch, tmp_path):
    path = write(tmp_path / "a", sheet(batch, "a"))
    with pytest.raises(ValueError):
        key.read_sheet(key.Batch("other", batch.orders), "a", path)


@pytest.mark.parametrize("status", ["blocked", "review"])
def test_require_screening_clearance(monkeypatch, status, tmp_path):
    monkeypatch.setattr(key, "verify_round", lambda _: {"screening": {"status": status}})
    with pytest.raises(ValueError, match="분리"):
        key.load_round(tmp_path)


def test_missing_private_round(tmp_path):
    with pytest.raises(ValueError, match="비공개"):
        key.load_round(tmp_path)


def test_invalid_seat(batch):
    with pytest.raises(ValueError):
        key.packet(batch, "c")
