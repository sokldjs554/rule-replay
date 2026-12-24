"""Run without implementing either student function or accessing review responses."""

import json
from dataclasses import replace
from zipfile import ZipFile

import pytest
from retest_demo import HISTORY, ROWS, V8

from rule_replay import store
from rule_replay.experiments.retest_inputs import validate_retest, validate_slice
from rule_replay.holdout import retest_pool, retest_protocol, return_key
from rule_replay.holdout.return_pool import STRATA, Order
from rule_replay.policy.document import digest


def test_frozen_protocol_and_round():
    retest_protocol.verify_protocol()
    record = json.loads(store.data_file(retest_pool.RECORD))
    assert digest(record) == "fa76294e5efc31fa0ee7b48927b26a2cfe42568b314b53ad4fa4c1701087fd6b"
    assert record["protocol"] == retest_protocol.LOCK
    assert record["candidates_digest"] == retest_pool.CANDIDATES
    assert record["release_evidence"] is False
    assert record["history_candidate_pairs"] == 441 * 48
    assert record["candidate_pairs"] == 48 * 47 // 2
    report = record["exposure"]
    assert report["decision"] == "ready" and not report["release_evidence"]
    assert {r["group"]: r["n"] for r in report["groups"]} == dict.fromkeys(STRATA, 8)
    assert report["novel_v8"] == report["distinct_novel_v8"] == 19


def test_protocol_drift(monkeypatch):
    monkeypatch.setattr(retest_protocol, "QUOTA", 9)
    with pytest.raises(ValueError):
        retest_protocol.verify_protocol()


def test_tampered_screening(monkeypatch):
    record = json.loads(store.data_file(retest_pool.RECORD))
    record["exposure"]["novel_v8"] += 1
    monkeypatch.setattr(retest_pool, "summary", lambda _: record)
    with pytest.raises(ValueError):
        retest_pool.verify(None)


@pytest.mark.parametrize("seat", ["a", "b"])
def test_blind_packet_roundtrip(tmp_path, seat):
    order = Order(
        id="Order60",
        family="Family60",
        product="general",
        question="연습용 반품",
        purchase="2027-03-01T00:10:00+09:00",
        receipt="2027-03-02T10:00:00+09:00",
        requested="2027-03-08T09:00:00+09:00",
    )
    batch = return_key.Batch("demo", (order,), return_key.RETEST_PROTOCOL)
    dest = tmp_path / "sheets"
    return_key.export(batch, dest)
    name = "Rule-Replay-60-" + seat.upper()
    with ZipFile(dest / (name + ".zip")) as z:
        assert z.namelist() == [name + ".html"]
        html = z.read(name + ".html").decode()
    assert "retest-key-" in html and "retry-key-" not in html and "· 60" in html
    assert order.id not in html and order.family not in html
    packet = return_key.packet(batch, seat)
    (item,) = packet.pop("orders")
    assert set(item) == {"key", "product", "times", "question"}
    path = tmp_path / "example.json"
    path.write_text(
        json.dumps(
            dict(**packet, kind="final", answers=[dict(key=item["key"], v7="승인", v8=None)])
        )
    )
    assert return_key.read_sheet(batch, seat, path)[order.id].v8 is None
    for protocol in (return_key.PROTOCOL, return_key.RETRY_PROTOCOL):
        with pytest.raises(ValueError):
            return_key.read_sheet(replace(batch, protocol=protocol), seat, path)
    with pytest.raises(ValueError):
        return_key.read_sheet(batch, "b" if seat == "a" else "a", path)


@pytest.mark.parametrize("rows", [(), V8, V8[::-1], ROWS[::2]])
def test_demo_inputs(rows):
    validate_slice(rows)
    validate_retest(HISTORY, ROWS)


@pytest.mark.parametrize(
    "rows", [None, [], (None,), ROWS, V8 + V8[:1], (replace(V8[0], candidate="maybe"),)]
)
def test_slice_validation(rows):
    with pytest.raises(ValueError):
        validate_slice(rows)


@pytest.mark.parametrize(
    ("history", "rows"),
    [
        ((), ROWS),
        (list(HISTORY), ROWS),
        ((None,), ROWS),
        (HISTORY, ()),
        (HISTORY, V8),
        (HISTORY, ROWS[1:]),
        (HISTORY, ROWS + ROWS),
    ],
)
def test_round_validation(history, rows):
    with pytest.raises(ValueError):
        validate_retest(history, rows)


@pytest.fixture
def capture():
    from retest_demo import window

    from rule_replay.experiments.retry_inputs import Request

    order = Order(
        id="Toy",
        family="ToyFamily",
        product="general",
        question="연습용 반품",
        purchase="2027-03-01T00:10:00+09:00",
        receipt="2027-03-02T10:00:00+09:00",
        requested="2027-03-03T09:00:00+09:00",
    )
    batch = return_key.Batch("demo", (order,), return_key.RETEST_PROTOCOL)
    requests = tuple(Request("Toy", v, window(2, v), "거절", "거절", 10, 2) for v in ("v7", "v8"))
    return batch, requests


def test_proposals_precede_key(capture, monkeypatch):
    from rule_replay.experiments import corroboration, retest_trial

    batch, requests = capture
    events = []
    propose = corroboration.propose

    def watch(trace, source):
        events.append(trace.binding)
        return propose(trace, source)

    def key():
        assert len(events) == len(set(events)) == 2
        events.append("key")
        return {("Toy", v): "승인" for v in ("v7", "v8")}

    monkeypatch.setattr(corroboration, "propose", watch)
    rows = retest_trial.compare(batch, requests, key)
    assert len(rows) == 2 and events[-1] == "key"
    assert all(r.prior.shadow == "검토" and r.candidate == "승인" for r in rows)


@pytest.mark.parametrize("fault", ["version", "facts", "length", "round"])
def test_reject_before_key(capture, fault):
    from rule_replay.experiments.retest_trial import compare

    batch, requests = capture
    first, second = requests
    if fault == "version":
        requests = requests[::-1]
    elif fault == "facts":
        requests = (replace(first, facts=replace(first.facts, elapsed=3)), second)
    elif fault == "length":
        requests = (first,)
    else:
        batch = replace(batch, protocol=return_key.RETRY_PROTOCOL)
    with pytest.raises(ValueError):
        compare(batch, requests, lambda: pytest.fail("정답표를 너무 일찍 읽었습니다."))
