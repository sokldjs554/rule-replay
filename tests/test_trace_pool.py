"""The public exercise must not accept or reveal a private draft."""

import json
from collections import Counter

import pytest

from rule_replay.holdout import trace_pool as pool
from rule_replay.holdout import traces
from rule_replay.policy.document import digest


def test_only_public_traces_are_served(client):
    path = "/v1/experiments/trace-overlap"
    body = client.get(path).json()
    assert client.get(path).json() == body
    assert body["scope"] == "public-exercise" and not body["release_evidence"]
    assert body["digest"] == digest(
        [body["traces"], body["exact_groups"], body["threshold"], body["pairs"]]
    )
    assert body["exact_groups"] == [["C-01", "C-02"], ["T-01", "T-02"]]
    assert [len(t["tokens"]) for t in body["traces"]] == [7, 7, 6, 9, 9, 8]
    for row in body["traces"]:
        assert set(row) == {"id", "domain", "split", "family", "tokens"}
    assert client.post(path, json={"folder": "private"}).status_code == 405


def test_projection_retains_redeliveries_and_ignores_raw_ids():
    public = traces.references()
    retry = traces.tokens(public["T-retry"])
    assert retry[4] == retry[5] and "E01" not in str(retry)
    reissue = traces.tokens(public["T-reissue"])
    assert reissue[5] != reissue[6]
    assert "ledger:unknown" in traces.tokens(public["T-unavailable"])
    assert traces.tokens(public["C-pending"]) != traces.tokens(public["C-cancelled"])
    assert pool.family(public["C-pending"]) == pool.family(public["C-cancelled"])
    assert pool.family(public["T-retry"]) == pool.family(public["T-late"])


def test_family_and_matching_sequences_connect_only_within_domain():
    rows = traces.demo().traces
    a, b, c = rows[:3]
    assert traces.exact((a, b, c.model_copy(update={"family": b.family}))) == (
        ("T-01", "T-02", "T-03"),
    )
    assert not traces.exact((a, b.model_copy(update={"family": a.family, "domain": "consent"})))


@pytest.mark.parametrize("seed", ["0" * 32, "1" * 32, "a" * 32])
def test_reproducible_unscored_pool(seed):
    draft = pool.generate(seed)
    assert draft == pool.generate(seed) and not draft.release_evidence
    rows = draft.candidates
    assert Counter((r.evidence.domain, r.split) for r in rows) == {
        ("travel", "calibration"): 10,
        ("travel", "locked"): 15,
        ("consent", "calibration"): 10,
        ("consent", "locked"): 20,
    }
    public = traces.references()
    assert len(public) == 18
    families = {pool.family(r.evidence) for r in rows}
    assert len(families) == 55 and families.isdisjoint(pool.family(p) for p in public.values())
    assert not traces.exact(traces.development(public) + tuple(r.trace() for r in rows))
    for row in rows:
        keys = set(row.evidence.model_dump())
        assert keys in ({"domain", "notices", "effects"}, {"domain", "events", "proof"})


def test_private_file_refuses_overwrite_and_changed_split(tmp_path):
    folder = tmp_path / "draft"
    original = pool.create(folder)
    with pytest.raises(FileExistsError):
        pool.create(folder)
    assert pool.check(folder) == original
    path = folder / "draft.json"
    data = json.loads(path.read_bytes())
    row = data["candidates"][0]
    row["split"] = "locked" if row["split"] == "calibration" else "calibration"
    path.write_text(json.dumps(data), encoding="utf8")
    with pytest.raises(ValueError, match="재현"):
        pool.check(folder)


def test_cli_exports_only_counts(tmp_path, monkeypatch, capsys):
    folder = tmp_path / "sample"
    monkeypatch.setattr("sys.argv", ["trace_pool", "create", str(folder)])
    pool.main()
    text = capsys.readouterr().out
    data = pool.check(folder)
    assert "consent locked 20" in text
    assert data.seed not in text and all(c.id not in text for c in data.candidates)
