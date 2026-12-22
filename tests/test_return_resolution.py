"""End-to-end checks with simulated reviewers and synthetic inputs only."""

import json
from datetime import datetime, timedelta

import pytest

from rule_replay.holdout import return_key as key
from rule_replay.holdout import return_pool
from rule_replay.holdout import return_resolution as rr
from rule_replay.models import KST


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf8")
    return path


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


@pytest.fixture
def review(tmp_path, monkeypatch):
    start = datetime(2026, 12, 2, 21, 1, 4, tzinfo=KST)
    orders = tuple(
        return_pool.Order(
            id=f"hidden{i}",
            family=f"family{i}",
            product="general",
            purchase=start,
            receipt=start + timedelta(days=2),
            requested=start + timedelta(days=i + 3),
            question=f"가상 주문 {i}",
        )
        for i in range(48)
    )
    batch = key.Batch("synthetic", orders)
    monkeypatch.setattr(key, "load_round", lambda _: batch)
    for seat in ("a", "b"):
        packet = key.packet(batch, seat)
        rows = [dict(key=k, v7="승인", v8="승인") for k in key.mapping(batch, seat)]
        write(
            tmp_path / seat,
            dict(
                protocol=key.PROTOCOL, seat=seat, form=packet["form"], kind="final", answers=rows
            ),
        )
    return tmp_path, tmp_path / "a", tmp_path / "b", tmp_path / "output"


def change(path):
    data = read(path)
    data["answers"][0].update(v7=None, v8="거절")
    write(path, data)


@pytest.fixture
def pending(review):
    _, a, b, output = review
    change(a)
    summary = rr.run(*review)
    assert summary["status"] == "needs_review"
    assert summary["agreed_orders"] == 47
    assert summary["issues"] == 2
    assert summary["versions"]["v7"] == dict(
        total=48, paired=47, same=47, deferred=1, disagree=0, kappa=None
    )
    assert summary["versions"]["v8"] == dict(
        total=48, paired=48, same=47, deferred=0, disagree=1, kappa="0"
    )
    assert not (output / rr.FINAL).exists()
    doc = read(output / rr.TEMPLATE)
    assert "hidden" not in json.dumps(doc)
    assert len(doc["items"]) == 2
    assert all(i["value"] is None and i["reason"] == "" for i in doc["items"])
    for item in doc["items"]:
        item.update(value="검토", reason="적용 기준을 확인할 수 없음")
    doc["items"].reverse()
    return write(output / "decisions.json", doc)


def test_agreed_and_rechecked(review):
    _, a, b, out = review
    assert rr.run(*review)["status"] == "agreed"
    assert not out.exists()
    result = rr.run(*review, mode="freeze")
    assert result["orders"] == 48 and result["release_evidence"] is False
    assert "hidden" not in json.dumps(result)
    assert len(read(out / rr.FINAL)["answers"]) == 48
    for path in (a, b):
        data = read(path)
        data["answers"].reverse()
        write(path, data)
    assert rr.run(*review, mode="verify") == result
    assert rr.run(*review, mode="freeze") == result
    with pytest.raises(ValueError):
        rr.run(*review, mode="freeze", rulings=a)


def test_recheck_requires_original_file(review):
    with pytest.raises(ValueError):
        rr.run(*review, mode="verify")
    rr.run(*review, mode="freeze")
    final = review[-1] / rr.FINAL
    final.write_text("changed")
    for mode in ("verify", "freeze"):
        with pytest.raises(ValueError):
            rr.run(*review, mode=mode)
    assert final.read_text() == "changed"


def test_adjudication_preserves_audit(review, pending):
    with pytest.raises(ValueError, match="누락"):
        rr.run(*review, mode="freeze")
    summary = rr.run(*review, mode="freeze", rulings=pending)
    assert summary["issues"] == 2
    doc = read(review[-1] / rr.FINAL)
    assert doc["before_adjudication"]["agreed_orders"] == 47
    assert len(doc["rulings"]) == 2
    assert [r["adjudicated"] for r in doc["answers"] if r["adjudicated"]] == [["v7", "v8"]]
    changed = read(pending)
    changed["items"].reverse()
    assert rr.run(*review, mode="verify", rulings=write(pending, changed)) == summary
    changed["items"][0]["reason"] = "다른 사유"
    with pytest.raises(ValueError):
        rr.run(*review, mode="verify", rulings=write(pending, changed))


@pytest.mark.parametrize(
    "field,value",
    [
        ("key", "other"),
        ("version", "v7"),
        ("issue", "deferred"),
        ("product", "fresh"),
        ("question", "수정"),
        ("times_kst", ["a", "b", "c"]),
        ("reason", "  "),
        ("value", None),
        ("extra", True),
        ("value", "보류"),
    ],
)
def test_modified_or_incomplete_review(review, pending, field, value):
    doc = read(pending)
    doc["items"][0][field] = value
    with pytest.raises(ValueError):
        rr.run(*review, mode="freeze", rulings=write(pending, doc))
    assert not (review[-1] / rr.FINAL).exists()


@pytest.mark.parametrize("action", ["remove", "duplicate", "source", "changed_votes", "progress"])
def test_wrong_round_or_set(review, pending, action):
    doc = read(pending)
    if action == "remove":
        doc["items"].pop()
    elif action == "duplicate":
        doc["items"].append(doc["items"][0])
    elif action == "source":
        doc["source"] = "another round"
    else:
        sheet = read(review[2])
        if action == "changed_votes":
            sheet["answers"][1]["v7"] = "거절"
        else:
            sheet["kind"] = "progress"
        write(review[2], sheet)
    with pytest.raises(ValueError):
        rr.run(*review, mode="freeze", rulings=write(pending, doc))
    assert not (review[-1] / rr.FINAL).exists()


def test_cli_does_not_print_private_data(review, monkeypatch, capsys):
    change(review[1])
    monkeypatch.setattr("sys.argv", ["return_resolution", "audit", *map(str, review)])
    with pytest.raises(SystemExit) as stop:
        rr.main()
    assert stop.value.code == 1
    output = capsys.readouterr()
    assert json.loads(output.out)["issues"] == 2
    assert all(s not in output.out + output.err for s in ("hidden", "가상 주문", "승인", "거절"))
