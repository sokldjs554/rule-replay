"""Independent sequence checks and public/private overlap boundaries."""

from itertools import combinations, product

import pytest

from rule_replay.holdout import trace_pool
from rule_replay.holdout.trace_overlap import Pair, Trace, lcs_length, review_pairs


def subsequences(tokens):
    return {s for size in range(len(tokens) + 1) for s in combinations(tokens, size)}


def test_lcs_against_exhaustive_subsequences():
    samples = [tokens for n in range(6) for tokens in product(("a", "b", "c"), repeat=n)]
    all_subs = {t: subsequences(t) for t in samples}
    for a, b in product(samples, repeat=2):
        assert lcs_length(a, b) == max(map(len, all_subs[a] & all_subs[b])), (a, b)


def test_all_thresholds_without_pruning():
    rows = tuple(
        Trace(
            id=f"R{i:02}",
            domain=("travel", "consent")[i % 2],
            split=("dev", "calibration", "locked")[i % 3],
            family="shared",
            tokens=tuple(s),
        )
        for i, s in enumerate(
            ["a", "b", "ab", "bba", "a", "bb", "ba", "ab", "aaaa", "b", "abc", "aba"]
        )
    )
    subs = {r.id: subsequences(r.tokens) for r in rows}
    eligible = [
        Pair(a.id, b.id, max(map(len, subs[a.id] & subs[b.id])), len(a.tokens) + len(b.tokens))
        for a, b in combinations(rows, 2)
        if a.domain == b.domain and a.split != b.split
    ]
    for limit in range(1, 101):
        expected = tuple(p for p in eligible if (200 * p.common) // p.total >= limit)
        assert review_pairs(rows[::-1], limit) == expected


@pytest.mark.parametrize(
    ("threshold", "counts"), [(1, (3, 3)), (90, (3, 3)), (93, (1, 3)), (95, (1, 1)), (100, (1, 1))]
)
def test_demo_thresholds(client, threshold, counts):
    url = "/v1/experiments/trace-overlap"
    initial = client.get(url).json()
    result = client.get(url, params={"threshold": threshold}).json()
    assert result["threshold"] == threshold
    assert (
        result["traces"] == initial["traces"] and result["exact_groups"] == initial["exact_groups"]
    )
    assert (initial["digest"] == result["digest"]) == (threshold == 90)
    assert (
        tuple(sum(p["left"].startswith(d) for p in result["pairs"]) for d in ("T", "C")) == counts
    )
    assert all(200 * p["common"] >= threshold * p["total"] for p in result["pairs"])


@pytest.mark.parametrize("bad", ["0", "101", "90.1", "true", ""])
def test_bad_threshold(client, bad):
    assert (
        client.get("/v1/experiments/trace-overlap", params={"threshold": bad}).status_code == 422
    )


def test_private_queue_is_local_and_preserves_draft(tmp_path, client, capsys, monkeypatch):
    folder = tmp_path / "private"
    draft = trace_pool.create(folder)
    initial = (folder / "draft.json").read_bytes()
    monkeypatch.setattr("sys.argv", ["trace_pool", "audit", str(folder)])
    trace_pool.main()
    queue = folder / "overlap-90.json"
    before = queue.read_bytes()
    data = trace_pool.ReviewQueue.model_validate_json(before)
    assert data.threshold == 90 and not data.release_evidence
    assert data == trace_pool.audit(folder)
    assert (folder / "draft.json").read_bytes() == initial
    assert queue.read_bytes() == before
    public = client.get("/v1/experiments/trace-overlap", params={"folder": str(folder)}).text
    output = capsys.readouterr().out
    assert "검토 대상" in output
    assert draft.seed not in output + public + before.decode()
    assert all(row.id not in output + public for row in draft.candidates)
    assert b"tokens" not in before and b"notices" not in before
    queue.write_text("{}", encoding="utf8")
    with pytest.raises(ValueError):
        trace_pool.audit(folder)
    assert queue.read_text() == "{}"
