from key_demo import ROWS, RULINGS

from rule_replay.holdout.trace_key import Cell, Issue, load, payload


def test_demo_uses_only_fictional_votes():
    assert len(ROWS) == 4 and len(RULINGS) == 2
    assert {r.case_id for r in ROWS} == {"C1", "T1", "T2"}


def test_explicit_empty_is_not_missing():
    assert Cell("C", "uses", (), "agreement").value == ()
    assert Issue("C", "erasure", "deferred").reason == "deferred"
    assert ROWS[2].b is None


def test_public_form_needs_no_private_files():
    batch = load()
    assert batch.scope == "demo" and len(batch.cases) == 4
    assert payload(batch, "A")["form"] != payload(batch, "B")["form"]
