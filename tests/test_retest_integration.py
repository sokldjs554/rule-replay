"""Round 60 uses synthetic fixtures in CI, with no private data or model dependency."""

import json
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from rule_replay.experiments import independent_retry, retest_capture, retest_trial
from rule_replay.experiments import policy_capture as cpu
from rule_replay.holdout import retest_protocol, retest_review, return_key, return_pool
from rule_replay.models import KST
from rule_replay.policy.document import digest


@pytest.fixture
def review(tmp_path):
    start = datetime(2027, 4, 2, 23, tzinfo=KST)
    order = return_pool.Order(
        id="Toy",
        family="Fixture",
        product="general",
        question="반품 신청",
        purchase=start,
        receipt=start + timedelta(hours=1),
        requested=start + timedelta(days=9),
    )
    batch = return_key.Batch("demo", (order,), return_key.RETEST_PROTOCOL)
    folder = tmp_path / "review"
    folder.mkdir()
    for seat in ("a", "b"):
        packet = return_key.packet(batch, seat)
        (item,) = packet.pop("orders")
        packet.update(
            kind="final",
            answers=[dict(key=item["key"], v7="거절", v8="승인" if seat == "a" else "거절")],
        )
        (folder / f"retest-key-{seat}.json").write_text(json.dumps(packet))
    return batch, tmp_path


def resolve(batch, root):
    assessment = retest_review.assessment(batch, root / "review")
    (item,) = assessment.template["items"]
    assert item["version"] == "v8" and item["value"] is None
    item.update(value="승인", reason="일반 상품 14일 이내")
    (root / "review/retest-rulings-complete.json").write_text(json.dumps(assessment.template))
    return retest_review.resolve(batch, root, freeze=True)


def test_blocks_unresolved_and_wrong_round(review):
    batch, root = review
    with pytest.raises((OSError, ValueError)):
        retest_review.resolve(batch, root, freeze=True)
    assert not (root / "freeze.json").exists()
    with pytest.raises(ValueError):
        retest_review.resolve(replace(batch, protocol=return_key.RETRY_PROTOCOL), root)


@pytest.mark.parametrize(
    "file",
    [
        "review/retest-key-final.json",
        "freeze.json",
        "review/retest-rulings-complete.json",
        "review/retest-key-a.json",
    ],
)
def test_binding_preserves_original_agreement(review, file):
    batch, root = review
    key = resolve(batch, root)
    assert key["before_adjudication"]["issues"] == 1
    assert key["answers"][0]["adjudicated"] == ("v8",)
    assert retest_review.resolve(batch, root) == key
    (root / file).write_text("{}")
    with pytest.raises(ValueError):
        retest_review.resolve(batch, root)


def test_record_requires_the_locked_round(review):
    batch, root = review
    resolve(batch, root)
    with pytest.raises(ValueError):
        retest_capture.record(batch, root, Path("no-model"))
    assert not (root / "capture.jsonl").exists()


def test_record_and_replay_same_trace_without_exposing_answers(review, monkeypatch):
    batch, root = review
    key = resolve(batch, root)
    frozen = digest(json.loads((root / "freeze.json").read_bytes()))
    monkeypatch.setattr(retest_capture, "FREEZE", frozen)
    calls = []

    def generate(model, path, prompts, *, focused):
        assert focused and model == "0.5B" and len(prompts) == 1
        (((order_id, version), text),) = prompts.items()
        calls.append(version)
        response = cpu.Response(
            case_id=order_id,
            version=version,
            prompt_digest=digest(text),
            finish="stop",
            text='{"decision":"거절"}',
            input_tokens=100,
            output_tokens=4,
        )
        return cpu.Capture(
            model=model,
            plan_digest=cpu.plan_digest(focused=True),
            weights_sha256=cpu.MODELS[model]["sha256"],
            responses=(response,),
            release_evidence=False,
        )

    monkeypatch.setattr(cpu, "generate", generate)
    (root / "review").rename(root / "hidden")
    retest_capture.record(batch, root, Path("no-model"))
    assert calls == ["v7", "v8", "v8"]
    path = root / "capture.jsonl"
    assert path.stat().st_mode & 0o077 == 0
    with pytest.raises(FileExistsError):
        retest_capture.record(batch, root, Path("no-model"))
    lines = [json.loads(line) for line in path.read_text().splitlines()]
    rows, usage = independent_retry.read_trace(
        batch, iter(lines), protocol=retest_protocol.LOCK, freeze=frozen
    )
    assert usage["original"]["calls"] == 2 and usage["retry"]["calls"] == 1
    trials = retest_trial.compare(
        batch, rows, lambda: {("Toy", v): key["answers"][0][v] for v in ("v7", "v8")}
    )
    assert [r.prior.shadow for r in trials] == ["거절", "검토"]
    assert [r.candidate for r in trials] == ["거절", "승인"]
    with pytest.raises(ValueError):
        independent_retry.read_trace(batch, iter(lines), protocol="wrong", freeze=frozen)


def test_weighted_changes_match_mean_of_per_condition_means():
    """Check the submitted fractions against a second, direct average of paired differences."""
    from fractions import Fraction
    from random import Random
    from statistics import mean

    from rule_replay.experiments.policy_focus import WindowFacts
    from rule_replay.experiments.residual_inputs import Trial
    from rule_replay.experiments.retest import score_windows
    from rule_replay.experiments.retry_inputs import Scored

    rng = Random(60)
    for n in range(1, 49):
        rows = []
        changes = {}
        for i in range(n):
            facts = WindowFacts(rng.choice([1, 1, 1, 2, 5, 7]), 14, "days", True, "confirmed")
            old = rng.choice([None, "검토", "승인"])
            new = rng.choice([None, "검토", "승인", "거절"])
            trial = Trial(Scored(str(i), "v8", facts, old, False, None, old, "승인"), new)
            rows.append(trial)
            changes.setdefault(facts, []).append(Fraction((new == "승인") - (old == "승인")))
        result = score_windows(tuple(rows))
        assert result.micro == mean(x for group in changes.values() for x in group)
        assert result.macro == mean(Fraction(mean(group)) for group in changes.values())
        assert result == score_windows(tuple(reversed(rows)))


def test_public_retest_api_and_exact_splits(client):
    from rule_replay.experiments import retest_report
    from rule_replay.showcase import build

    url = "/v1/experiments/return-retest"
    response = client.get(url)
    assert response.status_code == 200
    payload = response.json()
    assert payload == json.loads(build.evidence(build.revision()))["return_retest"]
    assert client.post(url).status_code == 405
    measured = retest_report.report()
    assert measured.audit.orders == 48
    assert measured.review.agreed_orders == 41
    assert measured.original.calls == 96
    for version, n in (("v7", 17), ("v8", 19)):
        scores = getattr(measured.result, version)
        counts = getattr(measured, version)
        assert scores.novel.n == scores.novel.distinct == n
        assert scores.overall.n == scores.seen.n + scores.novel.n == 48
        assert counts.overall.before == counts.seen.before + counts.novel.before
        assert counts.overall.after == counts.seen.after + counts.novel.after
        assert scores.overall.micro * 48 == counts.overall.after - counts.overall.before
    assert all(payload[k]["release_evidence"] is False for k in ("result", "review", "audit"))


def test_public_retest_blocks_tampered_measurements(client, monkeypatch):
    from rule_replay import store
    from rule_replay.experiments import retest_report

    get = store.data_file
    record = json.loads(get(retest_report.RECORD))
    record["v8"]["novel"]["after"] += 1
    monkeypatch.setattr(
        store,
        "data_file",
        lambda name: json.dumps(record) if name == retest_report.RECORD else get(name),
    )
    assert client.get("/v1/experiments/return-retest").status_code == 503
