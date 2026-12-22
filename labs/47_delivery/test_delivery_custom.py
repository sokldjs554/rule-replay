from dataclasses import replace

from delivery import classify_round, summarize

from rule_replay.showcase.delivery import Decision, Probe, Reply, RoundResult
from rule_replay.showcase.inputs import FILES, Check


def _clean_probe():
    replies = tuple(Reply(name, 200, True, "equal") for name in FILES)
    return Probe("47af" * 10, replies, Check(True, (), ()))


def test_changed_file_during_outage():
    clean = _clean_probe()
    changes = {
        "demo.css": Reply("demo.css", 503),
        "evidence.json": Reply("evidence.json", 200, True, "changed"),
    }
    replies = tuple(changes.get(r.name, r) for r in clean.replies)
    mixed = Probe(clean.commit, replies, None)
    expected = RoundResult("block", ("evidence.json",), ("demo.css",))

    assert classify_round(mixed) == expected
    assert classify_round(replace(mixed, replies=replies[::-1])) == expected
    assert summarize((mixed, clean, clean)) == Decision("blocked", 2, 1)


def test_interrupted_streak_at_limit():
    clean = _clean_probe()
    replies = tuple(Reply(r.name, 429) if r.name == "mark.svg" else r for r in clean.replies)
    limited = Probe(clean.commit, replies, None)
    history = (limited, clean, limited, clean)

    assert summarize(history) == Decision("pending", 1, None)
    assert summarize((*history, clean)) == Decision("verified", 2, None)
    assert summarize((*history, limited)) == Decision("inconclusive", 0, None)
