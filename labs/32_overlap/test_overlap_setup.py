from rule_replay.holdout import traces


def test_public_only():
    data = traces.demo()
    assert not data.release_evidence and data.scope == "public-exercise"
    assert len(data.traces) == 6


def test_exact_groups():
    assert traces.demo().exact_groups == (("C-01", "C-02"), ("T-01", "T-02"))


def test_order_and_multiplicity_preserved():
    a, b, c = traces.demo().traces[:3]
    assert a.tokens == b.tokens
    assert a.tokens[4] == a.tokens[5]
    assert a.tokens[:-1] == c.tokens
