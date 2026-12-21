"""Check per-event changes against independent single-event scoring."""

from dataclasses import asdict, replace
from itertools import combinations, product

from rule_replay.experiments.decisions import compare_decisions, summarize_decisions
from rule_replay.holdout.scoring import compare_fields
from rule_replay.holdout.trace_scoring import Trial


def test_all_three_event_subsets_and_unavailable_answers():
    numbers = (3, 12, 51)
    options = [subset for n in range(4) for subset in combinations(numbers, n)]
    erasure = Trial("X", "erasure", "verified", "verified")

    def states(row):
        finding = compare_fields((row, erasure))[1]
        if finding.status == "unavailable":
            return dict.fromkeys(numbers, "missing")
        result = dict.fromkeys(numbers, "ok")
        result.update(dict.fromkeys(finding.missed, "unsafe"))
        result.update(dict.fromkeys(finding.extra, "error"))
        return result

    replies = [*options, None]
    for truth, old, new in product(options, replies, replies):
        first = Trial("X", "uses", truth, old, numbers)
        second = replace(first, actual=new)
        a, b = (first, erasure), (erasure, second)
        changes = compare_decisions(a, b)
        assert len(changes) == 4 and changes[0].field == "erasure"
        assert {r.seq: r.before for r in changes[1:]} == states(first)
        assert {r.seq: r.after for r in changes[1:]} == states(second)
        report = summarize_decisions(a, b)
        if old is None or new is None:
            assert report.unassessed == 3 and report.stable == 1
            assert sum(asdict(report).values()) == 4
            continue
        wrong_before = set(truth) ^ set(old)
        wrong_after = set(truth) ^ set(new)
        assert report.stable == 4 - len(wrong_before | wrong_after)
        assert report.fixed == len(wrong_before - wrong_after)
        assert report.broken == len(wrong_after - wrong_before)
        assert report.persistent == len(wrong_before & wrong_after)
        assert report.unassessed == 0
        assert report.new_unsafe == len(set(truth) & (set(old) - set(new)))
        assert report.cleared_unsafe == len(set(truth) & (set(new) - set(old)))


def test_public_prompt_comparison_preserves_v1_and_excludes_private_data(client, monkeypatch):
    import json
    from importlib.resources import files

    from rule_replay.experiments import trace_model, trace_prompt_plan, trace_results
    from rule_replay.holdout import trace_calibration

    def forbidden(*args, **kwargs):
        raise AssertionError("unexpected operator input or inference")

    monkeypatch.setattr(trace_model, "load", forbidden)
    monkeypatch.setattr(trace_prompt_plan, "check", forbidden)
    monkeypatch.setattr(trace_calibration, "prepare", forbidden)
    response = client.get("/v1/experiments/trace-prompts")
    assert response.status_code == 200
    data = response.json()
    raw = files("rule_replay").joinpath("data/trace_prompt_calibration.json").read_bytes()
    assert data == json.loads(raw)
    assert data["release_evidence"] is False
    assert data["scope"] == "calibration" and data["factor"] == "system_instruction"
    assert not any(
        k in raw
        for k in (b"case_id", b"seq", b"eligible", b"request", b"seed", b"locked", b"prompt")
    )
    prior = trace_results.recorded().model_dump(mode="json")
    assert data["model"] == prior["model"]
    assert sum(data["responses"].values()) == 20
    overall, domains = data["overall"], data["by_domain"]
    assert overall["v1"] == prior["overall"]["candidate"]
    for domain, result in domains.items():
        assert result["v1"] == prior["by_domain"][domain]["candidate"]
    for key in ("decisions", "v1", "v2"):

        def counts(group, key=key):
            return group[key] if key == "decisions" else group[key]["summary"]

        for field, value in counts(overall).items():
            assert value == sum(counts(r)[field] for r in domains.values())
    for result in [overall, *domains.values()]:
        comparison = result["comparison"]
        a = result["v1"]["summary"]
        b = result["v2"]["summary"]
        pairs = comparison["paired"]
        assert a["cases"] == b["cases"]
        assert a["exact_cases"] == pairs["both_pass"] + pairs["regressed"]
        assert b["exact_cases"] == pairs["both_pass"] + pairs["improved"]
        assert pairs["incomplete"] == 0
        assert pairs["delta"] == (b["exact_cases"] - a["exact_cases"]) / a["cases"]
        if not comparison["risk_unassessed"]:
            assert b["unsafe_cases"] - a["unsafe_cases"] == (
                comparison["new_unsafe"] - comparison["cleared_unsafe"]
            )
            d = result["decisions"]
            assert d["unassessed"] == 0

            def risks(run):
                return run["summary"]["missed_uses"] + sum(
                    run["by_field"][name]["unsafe"] for name in ("trip", "erasure")
                )

            assert risks(result["v2"]) - risks(result["v1"]) == (
                d["new_unsafe"] - d["cleared_unsafe"]
            )
