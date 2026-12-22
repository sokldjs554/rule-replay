"""Public examples. Expected values are explicit and independent of the learner's functions."""

from dataclasses import replace

import pytest
from delivery import classify_round, summarize

from rule_replay.showcase.delivery import Decision, Probe, Reply, RoundResult
from rule_replay.showcase.inputs import FILES, Check, Difference

SHA = "a1" * 20
GOOD = Probe(SHA, tuple(Reply(n, 200, True, "equal") for n in FILES), Check(True, (), ()))
FAILED = Check(False, ("files",), (Difference("app.js", "changed"),))


def sample(*updates, parity=None):
    by_name = {item.name: item for item in updates}
    return Probe(SHA, tuple(by_name.get(item.name, item) for item in GOOD.replies), parity)


WAIT = sample(Reply("app.js", 503))
BAD = sample(Reply("app.js", 200, True, "changed"), parity=FAILED)


@pytest.mark.parametrize("replies", [GOOD.replies, GOOD.replies[::-1]])
def test_round_clean(replies):
    assert classify_round(replace(GOOD, replies=replies)) == RoundResult("clean", (), ())


@pytest.mark.parametrize("status", [None, 408, 425, 429, 500, 502, 503, 504])
def test_round_temporary(status):
    assert classify_round(sample(Reply("demo.css", status))) == RoundResult(
        "retry", (), ("demo.css",)
    )


@pytest.mark.parametrize(
    "status",
    [101, 201, 204, 206, 301, 302, 304, 307, 308, 400, 401, 403, 404, 410, 418, 501, 505, 599],
)
def test_round_unexpected_http(status):
    assert classify_round(sample(Reply("mark.svg", status))) == RoundResult(
        "block", ("mark.svg",), ()
    )


@pytest.mark.parametrize("name", FILES)
@pytest.mark.parametrize(
    "media,body,expected",
    [
        (True, "unavailable", "retry"),
        (False, "unavailable", "block"),
        (False, "equal", "block"),
        (True, "oversize", "block"),
        (True, "changed", "block"),
        (False, "changed", "block"),
    ],
)
def test_round_body(name, media, body, expected):
    parity = GOOD.parity if body == "equal" else None
    if body == "changed":
        parity = Check(False, ("files",), (Difference(name, "changed"),))
    row = sample(Reply(name, 200, media, body), parity=parity)
    if expected == "retry":
        assert classify_round(row) == RoundResult("retry", (), (name,))
    else:
        assert classify_round(row) == RoundResult("block", (name,), ())


def test_round_independent_causes():
    row = sample(
        Reply("mark.svg", 404),
        Reply("demo.css", 200, False, "oversize"),
        Reply("evidence.json", None),
        Reply("app.js", 502),
    )
    result = RoundResult("block", ("demo.css", "mark.svg"), ("app.js", "evidence.json"))
    assert classify_round(row) == result
    assert classify_round(replace(row, replies=row.replies[::-1])) == result


@pytest.mark.parametrize("reason", ["html_commit", "data_commit", "mode"])
def test_round_parity_only(reason):
    row = replace(GOOD, parity=Check(False, (reason,), ()))
    assert classify_round(row) == RoundResult("block", (), ())


def test_round_missing_parity():
    assert classify_round(replace(GOOD, parity=None)) == RoundResult("retry", (), ())


@pytest.mark.parametrize(
    "row",
    [
        None,
        1,
        GOOD.replies,
        replace(GOOD, replies=list(GOOD.replies)),
        replace(GOOD, replies=GOOD.replies[:-1]),
        replace(GOOD, replies=GOOD.replies + (GOOD.replies[0],)),
        replace(GOOD, replies=GOOD.replies[:-1] + (GOOD.replies[0],)),
        replace(GOOD, replies=GOOD.replies[:-1] + (Reply("other", 404),)),
        replace(GOOD, replies=GOOD.replies[:-1] + (None,)),
        replace(GOOD, parity=True),
    ],
)
def test_round_invalid(row):
    with pytest.raises(ValueError):
        classify_round(row)


@pytest.mark.parametrize(
    "history,expected",
    [
        ((GOOD,), Decision("pending", 1, None)),
        ((WAIT,), Decision("pending", 0, None)),
        ((GOOD, GOOD), Decision("verified", 2, None)),
        ((GOOD, GOOD, GOOD), Decision("verified", 3, None)),
        ((GOOD, GOOD, WAIT), Decision("pending", 0, None)),
        ((GOOD, WAIT, GOOD), Decision("pending", 1, None)),
        ((WAIT, GOOD, GOOD), Decision("verified", 2, None)),
        ((WAIT,) * 4, Decision("pending", 0, None)),
        ((WAIT,) * 5, Decision("inconclusive", 0, None)),
        ((WAIT, WAIT, WAIT, GOOD, GOOD), Decision("verified", 2, None)),
        ((GOOD, WAIT, GOOD, WAIT, GOOD), Decision("inconclusive", 1, None)),
        ((BAD,), Decision("blocked", 0, 1)),
        ((BAD, GOOD, GOOD), Decision("blocked", 2, 1)),
        ((GOOD, BAD, WAIT, BAD, GOOD), Decision("blocked", 1, 2)),
        ((WAIT, WAIT, GOOD, GOOD, BAD), Decision("blocked", 0, 5)),
    ],
)
def test_history(history, expected):
    assert summarize(history) == expected


@pytest.mark.parametrize(
    "history",
    [
        None,
        GOOD,
        [GOOD],
        (),
        (GOOD,) * 6,
        (None,),
        (GOOD, 0),
        (BAD, replace(GOOD, commit=SHA[:-1] + "2")),
        (GOOD, GOOD, replace(WAIT, replies=())),
        (replace(GOOD, commit=SHA[:7]),),
        (replace(GOOD, commit=SHA.upper()),),
    ],
)
def test_history_invalid(history):
    with pytest.raises(ValueError):
        summarize(history)
