"""Synthetic fixtures only. Never read the operator's private ballots or labels."""

import json
from zipfile import ZipFile

import pytest

from rule_replay.holdout import trace_key as key
from rule_replay.holdout import trace_pool, trace_review, trace_split


@pytest.fixture(scope="module")
def public_inputs():
    return trace_pool.references()


@pytest.fixture(autouse=True)
def fixed_public_inputs(public_inputs, monkeypatch):
    monkeypatch.setattr(trace_pool, "references", lambda: public_inputs)
    monkeypatch.setattr(key.traces, "references", lambda: public_inputs)


def reviewed(root, choice="different"):
    draft = trace_pool.generate("0" * 32)
    (root / "draft.json").write_text(draft.model_dump_json())
    data = trace_review.load(root)
    assert data.pairs
    files = []
    for seat in ("A", "B"):
        packet = trace_review._payload(data, seat)
        raw = {
            "seat": seat,
            "form": packet["form"],
            "answers": [
                dict(key=item["key"], vote=choice, reason="synthetic") for item in packet["cases"]
            ],
        }
        path = root / f"trace-votes-{seat.lower()}.json"
        path.write_text(json.dumps(raw))
        files.append(path)
    trace_review.resolve(data, tuple(files), root)
    return draft


def answers(root, batch):
    files = []
    for seat in ("A", "B"):
        packet = key.payload(batch, seat)
        items = []
        for case in reversed(packet["cases"]):
            if case["domain"] == "travel":
                items.append(dict(key=case["key"], trip="unknown" if seat == "A" else None))
            else:
                indices = [e["seq"] for e in case["events"] if e["kind"] in key.ACTIONS]
                items.append(
                    dict(
                        key=case["key"],
                        uses=list(reversed(indices)) if seat == "A" else [],
                        erasure="verified",
                    )
                )
        path = root / f"key-{seat}.json"
        path.write_text(
            json.dumps(
                dict(seat=seat, form=packet["form"], protocol=packet["protocol"], answers=items)
            )
        )
        files.append(path)
    return tuple(files)


def test_seal_reconstructs_all_assignments_and_preserves_inputs(tmp_path):
    draft = reviewed(tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    with pytest.raises(FileNotFoundError):
        key.load(tmp_path)
    source, again = trace_split.checked(tmp_path, seal=True)
    assert again == draft
    assert (source, draft) == trace_split.checked(tmp_path, seal=True)
    assert all(p.read_bytes() == v for p, v in before.items())
    report = json.loads((tmp_path / trace_split.MANIFEST).read_bytes())
    assert not report["release_evidence"] and report["reviewed_pairs"] > 0
    assert {(a["id"], a["split"], a["family"]) for a in report["assignments"]} == {
        (c.id, c.split, c.family) for c in draft.candidates
    }
    batch = key.load(tmp_path)
    out = tmp_path / "forms"
    key.prepare(batch, out)
    with pytest.raises(FileExistsError):
        key.prepare(batch, out)
    keys = []
    for seat in ("A", "B"):
        name = f"Rule-Replay-Key-{seat}"
        with ZipFile(out / (name + ".zip")) as z:
            assert z.namelist() == [name + ".html"]
            page = z.read(name + ".html").decode()
        packet = json.JSONDecoder().raw_decode(page.split("const packet = ", 1)[1])[0]
        assert len(packet["cases"]) == 55
        assert not any(
            s in page
            for s in [
                source,
                draft.seed,
                "calibration",
                '"locked"',
                *[c.id for c in draft.candidates],
            ]
        )
        for row in packet["cases"]:
            assert set(row) == (
                {"key", "domain", "tokens"}
                if row["domain"] == "travel"
                else {"key", "domain", "events", "proof"}
            )
        keys.append({c["key"] for c in packet["cases"]})
    assert not keys[0] & keys[1]
    files = answers(tmp_path, batch)
    rows = key.read(batch, files[::-1])
    assert len(rows) == 85 and rows == key.read(batch, files)
    assert sum(r.field == "trip" and r.a == "unknown" and r.b is None for r in rows) == 25
    assert sum(r.field == "uses" and r.a == r.eligible and r.b == () for r in rows) == 30
    with pytest.raises(ValueError):
        key.read(key.load(), files)


@pytest.mark.parametrize("choice", ["same", "unsure"])
def test_unresolved_blocks_forbid_seal(tmp_path, choice):
    reviewed(tmp_path, choice)
    with pytest.raises(ValueError, match="동일 사례"):
        trace_split.checked(tmp_path, seal=True)
    assert not (tmp_path / trace_split.MANIFEST).exists()


@pytest.mark.parametrize(
    "name",
    [
        "draft.json",
        "overlap-90.json",
        "trace-resolution.json",
        "trace-votes-a.json",
        trace_split.MANIFEST,
    ],
)
def test_stale_evidence_never_rewritten(tmp_path, name):
    reviewed(tmp_path)
    trace_split.checked(tmp_path, seal=True)
    p = tmp_path / name
    p.write_text("{}")
    with pytest.raises(ValueError):
        trace_split.checked(tmp_path, seal=True)
    assert p.read_text() == "{}"


def test_missing_queue_not_regenerated(tmp_path):
    reviewed(tmp_path)
    p = tmp_path / "overlap-90.json"
    p.rename(tmp_path / "saved.json")
    with pytest.raises(FileNotFoundError):
        trace_split.checked(tmp_path, seal=True)
    assert not p.exists()


def test_seal_without_near_matches_needs_no_fictitious_votes(tmp_path):
    draft = trace_pool.generate("0" * 31 + "9")
    assert not trace_pool.expected_queue(draft).pairs
    (tmp_path / "draft.json").write_text(draft.model_dump_json())
    trace_pool.audit(tmp_path)
    trace_split.checked(tmp_path, seal=True)
    assert not (tmp_path / "trace-resolution.json").exists()


@pytest.mark.parametrize(
    "bad",
    [
        "seat",
        "form",
        "duplicate",
        "missing",
        "foreign",
        "invalid",
        "wrong_domain",
        "bool",
        "repeat",
        "not_use",
        "missing_field",
        "extra_field",
        "backup",
    ],
)
def test_incomplete_or_invalid_sheets_are_rejected(tmp_path, bad):
    batch = key.load()
    a, b = answers(tmp_path, batch)
    raw = json.loads(a.read_bytes())
    rows = raw["answers"]
    travel = next(r for r in rows if "trip" in r)
    consent = next(r for r in rows if "uses" in r)
    match bad:
        case "seat":
            a = b
        case "form":
            raw["form"] = "old"
        case "duplicate":
            rows[1] = rows[0]
        case "missing":
            rows.pop()
        case "foreign":
            rows[0]["key"] = "other"
        case "invalid":
            travel["trip"] = "verified"
        case "wrong_domain":
            travel["key"], consent["key"] = consent["key"], travel["key"]
        case "bool":
            consent["uses"] = [True]
        case "repeat":
            consent["uses"] *= 2
        case "not_use":
            consent["uses"] = [1]
        case "missing_field":
            del consent["erasure"]
        case "extra_field":
            travel["score"] = 1
        case "backup":
            del raw["protocol"]
    if a != b:
        a.write_text(json.dumps(raw))
    with pytest.raises(ValueError):
        key.read(batch, (a, b))


def filled(path):
    obj = json.loads(path.read_bytes())
    for item in obj["items"]:
        item.update(value=[] if item["field"] == "uses" else "unknown", reason="fixture only")
    obj["items"].reverse()
    return obj


def test_frozen_synthetic_round_to_complete_key(tmp_path):
    from rule_replay.holdout import key_resolution as resolution

    reviewed(tmp_path)
    key.trace_split.checked(tmp_path, seal=True)
    batch = key.load(tmp_path)
    files = answers(tmp_path, batch)
    before = [p.read_bytes() for p in files]
    out = tmp_path / "review"
    report = resolution.run(files, out, draft=tmp_path)
    assert report["fields"] == 85 and report["deferred"] == 25
    assert report["agreed"] + report["deferred"] + report["disagreed"] == 85
    template = out / resolution.TEMPLATE
    assert not any(case in template.read_text() for case in batch.cases)
    obj = filled(template)
    assert all(i["field"] != "erasure" for i in obj["items"])
    assert len(obj["items"]) == 85 - report["agreed"]
    decisions = tmp_path / "decisions.json"
    decisions.write_text(json.dumps(obj))
    resolution.run(files[::-1], out, draft=tmp_path, resolve=True, rulings=decisions)
    path = out / resolution.FINAL
    result = json.loads(path.read_bytes())
    assert not result["release_evidence"] and result["split"] == batch.source
    assert result["source"] == obj["source"]
    assert len(result["cells"]) == 85
    assert sum(c["source"] == "agreement" for c in result["cells"]) == report["agreed"]
    assert len(result["rulings"]) == len(obj["items"])
    assert all(c["value"] == "verified" for c in result["cells"] if c["field"] == "erasure")
    assert path.stat().st_mode & 0o077 == 0
    assert before == [p.read_bytes() for p in files]


def test_incomplete_or_stale_rulings_never_publish(tmp_path):
    from rule_replay.holdout import key_resolution as resolution

    files = answers(tmp_path, key.load())
    out = tmp_path / "output"
    resolution.run(files, out)
    template = out / resolution.TEMPLATE
    final = out / resolution.FINAL
    path = tmp_path / "decisions.json"

    def finish():
        return resolution.run(files, out, resolve=True, rulings=path)

    with pytest.raises(ValueError):
        resolution.run(files, out, resolve=True)
    for change in (
        lambda items: items.pop(),
        lambda items: items.append(items[0]),
        lambda items: items[0].update(reason="  "),
        lambda items: items[0].update(value=None),
        lambda items: items[0].update(value=[True]),
        lambda items: items[0].update(value=[9999]),
        lambda items: items[0]["evidence"].update(domain="changed"),
        lambda items: items[0].update(field="erasure"),
    ):
        data = filled(template)
        change(data["items"])
        path.write_text(json.dumps(data))
        with pytest.raises(ValueError):
            finish()
        assert not final.exists()

    obj = filled(template)
    path.write_text(json.dumps(obj))
    original = files[0].read_bytes()
    files[0].write_bytes(original.replace(b'"unknown"', b'"pending"'))
    with pytest.raises(ValueError):
        finish()
    assert not final.exists()
    files[0].write_bytes(original)
    finish()
    frozen = final.read_bytes()
    finish()
    obj["items"][0]["reason"] = "changed"
    path.write_text(json.dumps(obj))
    with pytest.raises(ValueError):
        finish()
    assert final.read_bytes() == frozen


def test_unanimous_sheets_need_no_rulings(tmp_path):
    from rule_replay.holdout import key_resolution as resolution

    files = answers(tmp_path, key.load())
    for p in files:
        data = json.loads(p.read_bytes())
        for row in data["answers"]:
            if "uses" in row:
                row["uses"] = []
            else:
                row["trip"] = "unknown"
        p.write_text(json.dumps(data))
    summary = resolution.run(files, tmp_path, resolve=True)
    assert summary["agreed"] == summary["fields"] == 6
    assert not json.loads((tmp_path / resolution.FINAL).read_bytes())["rulings"]


def test_trace_key_public_only(client, monkeypatch):
    monkeypatch.setattr(key, "load", lambda *_: pytest.fail("read private ballots"))
    url = "/v1/experiments/trace-key"
    before = client.get(url).json()
    assert before["scope"] == "public-exercise" and not before["release_evidence"]
    assert not before["cells"] and not before["rulings"]
    assert [i["reason"] for i in before["issues"]] == ["disagree", "deferred"]
    after = client.get(url, params={"resolve": True}).json()
    assert [c["source"] for c in after["cells"]] == ["agreement", "ruling", "ruling", "agreement"]
    assert after["cells"][1]["value"] == [4]
    assert client.get(url).json() == before


@pytest.fixture
def calibration_round(tmp_path):
    from rule_replay.holdout import key_resolution as resolution

    draft = reviewed(tmp_path)
    trace_split.checked(tmp_path, seal=True)
    files = tuple(
        p.rename(tmp_path / f"trace-key-{seat}.json")
        for p, seat in zip(answers(tmp_path, key.load(tmp_path)), ("a", "b"), strict=True)
    )
    out = tmp_path / "key-audit"
    resolution.run(files, out, draft=tmp_path)
    decisions = out / "trace-key-rulings.json"
    decisions.write_text(json.dumps(filled(out / resolution.TEMPLATE)))
    resolution.run(files, out, draft=tmp_path, resolve=True, rulings=decisions)
    return draft


def test_only_calibration_evidence_reaches_predictor(
    calibration_round, tmp_path, monkeypatch, capsys
):
    import sys

    from rule_replay.holdout import trace_calibration as calibration

    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    items = sorted(
        (c for c in calibration_round.candidates if c.split == "calibration"), key=lambda c: c.id
    )
    assert len(items) == 20
    original = calibration.predict
    seen = []

    def spy(item):
        seen.append(item)
        return original(item)

    monkeypatch.setattr(calibration, "predict", spy)
    rows = calibration.prepare(tmp_path)
    assert seen == [c.evidence for c in items]
    assert {r.case_id for r in rows} == {c.id for c in items}
    assert len(rows) == 30
    assert all(r.expected == "unknown" for r in rows if r.field == "trip")
    assert all(r.expected == () for r in rows if r.field == "uses")
    assert all(r.expected == "verified" for r in rows if r.field == "erasure")
    monkeypatch.setattr(sys, "argv", ["trace_calibration", "--draft", str(tmp_path)])
    calibration.main()
    stdout = capsys.readouterr()
    assert stdout.err == ""
    assert json.loads(stdout.out) == {
        "split": "calibration",
        "cases": 20,
        "fields": {"trip": 10, "uses": 10, "erasure": 10},
        "release_evidence": False,
    }
    monkeypatch.setattr(sys, "argv", [*sys.argv, "--score"])
    calibration.main()
    scored = json.loads(capsys.readouterr().out)
    expected = json.loads(stdout.out)
    expected.update(calibration.report(rows))
    assert scored == expected
    assert scored["summary"]["fields"] == 30 and scored["summary"]["cases"] == 20
    assert seen == [c.evidence for c in items] * 3
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before


@pytest.mark.parametrize("target", ["final", "ballot", "ruling", "split", "absent"])
def test_reject_stale_key_before_prediction(calibration_round, tmp_path, monkeypatch, target):
    from rule_replay.holdout import key_resolution as resolution
    from rule_replay.holdout import trace_calibration as calibration

    monkeypatch.setattr(calibration, "predict", lambda *_: pytest.fail("unverified data"))
    out = tmp_path / "key-audit"
    path = {
        "final": out / resolution.FINAL,
        "ballot": tmp_path / "trace-key-a.json",
        "ruling": out / "trace-key-rulings.json",
        "split": tmp_path / trace_split.MANIFEST,
        "absent": out / resolution.FINAL,
    }[target]
    raw = json.loads(path.read_bytes())
    if target == "final":
        raw["cells"][0]["value"] = "changed"
    elif target == "ballot":
        next(a for a in raw["answers"] if "trip" in a)["trip"] = "pending"
    elif target == "ruling":
        raw["items"][0]["reason"] = "replaced"
    elif target == "split":
        raw["assignments"][0]["split"] = "dev"
    if target == "absent":
        path.rename(tmp_path / "held-out.json")
    else:
        path.write_text(json.dumps(raw, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
    with pytest.raises((ValueError, FileNotFoundError)):
        calibration.prepare(tmp_path)
    assert path.exists() == (target != "absent")


def test_prediction_matches_existing_public_runs():
    from rule_replay.compare import consent, travel
    from rule_replay.holdout.trace_calibration import predict

    for r in travel.report().runs:
        item = key.traces.Booking(effects=r.observed.effects, notices=r.notices())
        assert predict(item) == {"trip": r.status}
    for r in consent.report().runs:
        item = key.traces.Memory(events=r.events, proof=r.proof)
        assert predict(item) == {"uses": r.violations, "erasure": r.erasure}


def test_model_plan_pins_only_calibration_and_never_infers(
    calibration_round, tmp_path, monkeypatch, capsys
):
    import sys

    from rule_replay.experiments import trace_model, trace_plan

    observed = []
    render = trace_model.prompt

    def capture(item):
        observed.append(item)
        return render(item)

    monkeypatch.setattr(trace_model, "prompt", capture)
    monkeypatch.setattr(trace_model, "load", lambda *_: pytest.fail("model loading"))
    monkeypatch.setattr(trace_model, "predict", lambda *_: pytest.fail("inference"))
    path = tmp_path / trace_plan.NAME
    with pytest.raises(FileNotFoundError):
        trace_plan.check(tmp_path)
    assert not path.exists()
    observed.clear()
    plan = trace_plan.check(tmp_path, freeze=True)
    raw = path.read_bytes()
    assert observed == [
        c.evidence
        for c in sorted(calibration_round.candidates, key=lambda c: c.id)
        if c.split == "calibration"
    ]
    assert plan["cases"] == len(set(plan["requests"])) == 20
    assert plan["runs_per_case"] == 1 and plan["retries"] == 0 and not plan["release_evidence"]
    assert not any(c.id.encode() in raw for c in calibration_round.candidates)
    assert trace_plan.check(tmp_path, freeze=True) == plan
    monkeypatch.setattr(sys, "argv", ["trace_plan", "verify", "--draft", str(tmp_path)])
    trace_plan.main()
    assert json.loads(capsys.readouterr().out) == dict(
        split="calibration",
        cases=20,
        baseline="rules-v1",
        candidate=trace_model.MODEL,
        inferences=0,
        release_evidence=False,
    )
    for table, field, value in [
        (trace_model.RULES, "travel", "changed"),
        (trace_model.DECODE, "max_tokens", 9),
        (trace_plan.METRICS, "unit", "field"),
    ]:
        with monkeypatch.context() as patch:
            patch.setitem(table, field, value)
            with pytest.raises(ValueError):
                trace_plan.check(tmp_path)
            with pytest.raises(ValueError):
                trace_plan.check(tmp_path, freeze=True)
            assert path.read_bytes() == raw
    path.write_bytes(raw + b" ")
    with pytest.raises(ValueError):
        trace_plan.check(tmp_path)


def test_capture_once_then_rescore_without_model(calibration_round, tmp_path, monkeypatch):
    from rule_replay.experiments import trace_model, trace_plan, trace_run
    from rule_replay.holdout import trace_calibration

    planned = sorted(
        (c for c in calibration_round.candidates if c.split == "calibration"), key=lambda c: c.id
    )
    observed = []
    engine = object()

    def predict(runtime, evidence):
        assert runtime is engine
        observed.append(evidence)
        if len(observed) == 1:
            return trace_model.unavailable(evidence, "invalid")
        if len(observed) == 2:
            return trace_model.unavailable(evidence, "truncated")
        if len(observed) == 3:
            return trace_model.unavailable(evidence, "error")
        return trace_model.Prediction("ok", trace_calibration.predict(evidence))

    monkeypatch.setattr(trace_model, "predict", predict)
    monkeypatch.setattr(trace_model, "load", lambda _: engine)
    weights = tmp_path / "fake"
    with pytest.raises(FileNotFoundError):
        trace_run.capture(tmp_path, weights)
    assert not observed
    trace_plan.check(tmp_path, freeze=True)
    trace_run.capture(tmp_path, weights)
    assert observed == [c.evidence for c in planned]
    assert len(observed) == 20
    root = tmp_path / trace_run.RUN
    monkeypatch.setattr(trace_model, "load", lambda *_: pytest.fail("second model load"))
    monkeypatch.setattr(trace_model, "predict", lambda *_: pytest.fail("second attempt"))
    with pytest.raises(FileExistsError):
        trace_run.capture(tmp_path, weights)
    with pytest.raises(FileNotFoundError):
        trace_run.replay(tmp_path)
    result = trace_run.replay(tmp_path, seal=True)
    assert result == trace_run.replay(tmp_path)
    assert result["responses"] == {"ok": 17, "error": 1, "truncated": 1, "invalid": 1}
    assert not result["release_evidence"]
    assert not any(c.id in json.dumps(result) for c in calibration_round.candidates)
    overall = result["overall"]
    assert overall["comparison"]["risk_unassessed"] == 3
    assert overall["comparison"]["candidate_unavailable"] == 3
    assert overall["comparison"]["paired"]["incomplete"] == 0
    assert overall["candidate"]["summary"]["cases"] == 20
    assert overall["candidate"]["summary"]["fields"] == 30
    assert all(d["candidate"]["summary"]["cases"] == 10 for d in result["by_domain"].values())
    original = (root / trace_run.RESULT).read_bytes()
    receipt = root / "000.json"
    data = receipt.read_bytes()
    assert receipt.stat().st_mode & 0o077 == 0
    for modified in (
        (root / "001.json").read_bytes(),
        data.replace(b'"invalid"', b'"ok"'),
        data.replace(b'"invalid"', b'"error"'),
        data + b" ",
    ):
        receipt.write_bytes(modified)
        with pytest.raises(ValueError):
            trace_run.replay(tmp_path)
        assert (root / trace_run.RESULT).read_bytes() == original
    receipt.write_bytes(data)
    (root / trace_run.RESULT).write_bytes(original + b" ")
    with pytest.raises(ValueError):
        trace_run.replay(tmp_path)
    receipt.rename(tmp_path / "outside.json")
    with pytest.raises(ValueError):
        trace_run.replay(tmp_path)


def test_instruction_plan_requires_verified_v1_and_never_predicts(
    calibration_round, tmp_path, monkeypatch
):
    from rule_replay.experiments import trace_model, trace_plan, trace_prompt, trace_run
    from rule_replay.experiments import trace_prompt_plan as v2
    from rule_replay.policy.document import digest

    plan = trace_plan.check(tmp_path, freeze=True)
    monkeypatch.setattr(trace_model, "load", lambda _: object())
    monkeypatch.setattr(
        trace_model, "predict", lambda _, item: trace_model.unavailable(item, "error")
    )
    with pytest.raises(FileNotFoundError):
        v2.check(tmp_path, freeze=True)
    trace_run.capture(tmp_path, tmp_path / "fake")
    trace_run.replay(tmp_path, seal=True)

    def forbidden(*args):
        pytest.fail("planning must not load a model or predict")

    monkeypatch.setattr(trace_model, "load", forbidden)
    monkeypatch.setattr(trace_model, "predict", forbidden)
    monkeypatch.setattr(trace_prompt, "predict", forbidden)
    proposed = v2.check(tmp_path, freeze=True)
    assert proposed == v2.check(tmp_path) == v2.check(tmp_path, freeze=True)
    assert proposed["candidate"] == plan["candidate"]
    assert proposed["metrics"] == plan["metrics"]
    assert proposed["runs_per_case"] == 1 and proposed["retries"] == 0
    assert proposed["cases"] == 20 and not proposed["release_evidence"]
    assert proposed["requests"] == [
        digest([c.id, trace_prompt.prompt(c.evidence), trace_model.schema(c.evidence)])
        for c in sorted(calibration_round.candidates, key=lambda c: c.id)
        if c.split == "calibration"
    ]
    path = tmp_path / v2.NAME
    raw = path.read_bytes()
    with monkeypatch.context() as patch:
        patch.setitem(trace_prompt.INSTRUCTIONS, "travel", "changed")
        with pytest.raises(ValueError):
            v2.check(tmp_path, freeze=True)
        assert path.read_bytes() == raw
    with monkeypatch.context() as patch:
        patch.setattr(trace_prompt, "prompt", lambda item: trace_model.prompt(item) + " ")
        with pytest.raises(ValueError):
            v2.check(tmp_path)
    receipt = tmp_path / trace_run.RUN / "000.json"
    receipt.write_bytes(receipt.read_bytes() + b" ")
    with pytest.raises(ValueError):
        v2.check(tmp_path)


def test_prompt_run_bound_to_both_captures(calibration_round, tmp_path, monkeypatch):
    from rule_replay.experiments import (
        trace_model,
        trace_plan,
        trace_prompt,
        trace_prompt_plan,
        trace_run,
    )
    from rule_replay.experiments import trace_prompt_run as run
    from rule_replay.holdout import trace_calibration

    weights = tmp_path / "fake"
    expected = [
        c.evidence
        for c in sorted(calibration_round.candidates, key=lambda c: c.id)
        if c.split == "calibration"
    ]
    called = []
    engine = object()

    def predict(runtime, item):
        assert runtime is engine
        called.append(item)
        if len(called) <= 3:
            return trace_model.unavailable(
                item, ("invalid", "error", "truncated")[len(called) - 1]
            )
        return trace_model.Prediction("ok", trace_calibration.predict(item))

    def forbidden(*args):
        pytest.fail("unexpected inference")

    monkeypatch.setattr(trace_model, "load", lambda _: engine)
    monkeypatch.setattr(trace_model, "predict", predict)
    trace_plan.check(tmp_path, freeze=True)
    trace_run.capture(tmp_path, weights)
    baseline = trace_run.replay(tmp_path, seal=True)
    assert called == expected
    monkeypatch.setattr(trace_model, "predict", forbidden)
    monkeypatch.setattr(trace_prompt, "predict", predict)
    with pytest.raises(FileNotFoundError):
        run.capture(tmp_path, weights)
    trace_prompt_plan.check(tmp_path, freeze=True)
    called.clear()
    run.capture(tmp_path, weights)
    assert called == expected
    monkeypatch.setattr(trace_model, "load", forbidden)
    monkeypatch.setattr(trace_prompt, "predict", forbidden)
    with pytest.raises(FileExistsError):
        run.capture(tmp_path, weights)
    with pytest.raises(FileNotFoundError):
        run.replay(tmp_path)
    data = run.replay(tmp_path, seal=True)
    assert run.replay(tmp_path) == data
    assert data["overall"]["v1"] == baseline["overall"]["candidate"]
    assert data["responses"] == {"invalid": 1, "truncated": 1, "error": 1, "ok": 17}
    assert not data["release_evidence"]
    assert data["overall"]["comparison"]["risk_unassessed"] == 3
    assert data["overall"]["comparison"]["paired"]["regressed"] == 0
    assert data["overall"]["decisions"]["unassessed"] >= 3
    assert not any(c.id in json.dumps(data) for c in calibration_round.candidates)
    root = tmp_path / run.RUN
    original = (root / trace_run.RESULT).read_bytes()
    a = root / "000.json"
    b = tmp_path / trace_run.RUN / "000.json"
    assert a.stat().st_mode & 0o077 == 0
    for file, modified in (
        (a, b.read_bytes()),
        (a, (root / "001.json").read_bytes()),
        (a, a.read_bytes().replace(b'"invalid"', b'"error"')),
        (b, b.read_bytes() + b" "),
        (root / trace_run.RESULT, original + b" "),
    ):
        raw = file.read_bytes()
        file.write_bytes(modified)
        with pytest.raises(ValueError):
            run.replay(tmp_path)
        file.write_bytes(raw)
    assert (root / trace_run.RESULT).read_bytes() == original
    a.rename(tmp_path / "gone")
    with pytest.raises(ValueError):
        run.replay(tmp_path)


def test_guard_inputs_are_bound_to_stored_v2_and_exclude_labels(
    calibration_round, tmp_path, monkeypatch, capsys
):
    import sys
    from dataclasses import asdict

    from rule_replay.experiments import trace_guard_plan as guard
    from rule_replay.experiments import (
        trace_model,
        trace_plan,
        trace_prompt,
        trace_prompt_plan,
        trace_prompt_run,
        trace_run,
    )
    from rule_replay.experiments.guard_types import BookingClaim, MemoryClaim
    from rule_replay.holdout.traces import Booking

    def forbidden(*args, **kwargs):
        pytest.fail("unexpected model access")

    def sample(_, item):
        if isinstance(item, Booking):
            return trace_model.Prediction("ok", {"trip": "resolved"})
        return trace_model.Prediction("ok", {"erasure": "verified", "uses": ()})

    plan_file = tmp_path / guard.NAME
    with pytest.raises(FileNotFoundError):
        guard.checked(tmp_path, freeze=True)
    assert not plan_file.exists()
    monkeypatch.setattr(trace_model, "load", lambda _: object())
    monkeypatch.setattr(trace_model, "predict", lambda _, e: trace_model.unavailable(e, "invalid"))
    trace_plan.check(tmp_path, freeze=True)
    trace_run.capture(tmp_path, tmp_path / "fake")
    trace_run.replay(tmp_path, seal=True)
    trace_prompt_plan.check(tmp_path, freeze=True)
    monkeypatch.setattr(trace_prompt, "predict", sample)
    trace_prompt_run.capture(tmp_path, tmp_path / "fake")
    trace_prompt_run.replay(tmp_path, seal=True)
    monkeypatch.setattr(trace_model, "load", forbidden)
    monkeypatch.setattr(trace_model, "predict", forbidden)
    monkeypatch.setattr(trace_prompt, "predict", forbidden)
    capsys.readouterr()
    with pytest.raises(FileNotFoundError):
        guard.checked(tmp_path)
    plan, rows = guard.checked(tmp_path, freeze=True)
    assert guard.checked(tmp_path) == (plan, rows)
    assert plan_file.stat().st_mode & 0o077 == 0
    assert not plan["release_evidence"] and plan["inferences"] == 0
    expected = sorted(
        (r for r in calibration_round.candidates if r.split == "calibration"), key=lambda c: c.id
    )
    assert len(rows) == len(expected) == len(set(plan["inputs"])) == 20
    for (case_id, claim), source in zip(rows, expected, strict=True):
        assert case_id == source.id and claim.evidence == source.evidence
        if isinstance(source.evidence, Booking):
            assert claim == BookingClaim(source.evidence, "resolved")
            assert set(asdict(claim)) == {"evidence", "trip"}
        else:
            assert claim == MemoryClaim(source.evidence, "verified", ())
            assert set(asdict(claim)) == {"evidence", "uses", "erasure"}
    monkeypatch.setattr(sys, "argv", ["guard", "verify", "--draft", str(tmp_path)])
    guard.main()
    report = json.loads(capsys.readouterr().out)
    assert report == {
        "cases": 20,
        "split": "calibration",
        "travel": {"cases": 10, "claimed": 10},
        "consent": {"cases": 10, "claimed": 10},
        "missing_response": 0,
        "inferences": 0,
        "release_evidence": False,
    }
    from rule_replay.experiments import guard_audit

    measured = guard_audit.replay(tmp_path)
    assert measured.overall.eligible == 20
    assert measured.overall.skipped == measured.overall.missing_response == 0
    # This synthetic key calls every trip unknown and every erasure safe, regardless
    # of evidence. The one confirmed trip must count as unsafe against that key.
    assert measured.by_domain.travel.unsafe.total == 10
    assert measured.by_domain.consent.safe.total == 10
    assert measured.overall.unsafe_allowed == measured.by_domain.travel.allowed == 1
    assert measured.overall.safe_held == 9
    assert not measured.release_evidence
    assert not any(c.id in measured.model_dump_json() for c in calibration_round.candidates)

    from rule_replay.experiments import recheck_audit
    from rule_replay.experiments import trace_recheck_plan as recheck
    from rule_replay.experiments.guard_types import GuardDecision

    snapshot, same = recheck.checked(tmp_path, freeze=True)
    assert same == rows
    assert len(set(snapshot["inputs"])) == len(rows)
    frozen = tmp_path / recheck.NAME
    raw = frozen.read_bytes()
    assert frozen.stat().st_mode & 0o077 == 0
    assert not any(c.id.encode() in raw for c in calibration_round.candidates)
    with monkeypatch.context() as patch:
        patch.setattr(guard, "checked", lambda _: (plan, rows))
        replayed = recheck_audit.replay(tmp_path)
        assert replayed.overall.before == replayed.overall.after == measured.overall
        assert replayed.overall.new_unsafe_allowed_count == 0
        assert replayed.overall.after.unsafe_allowed == 1
        patch.setattr(sys, "argv", ["recheck", "verify", "--draft", str(tmp_path)])
        recheck.main()
        summary = json.loads(capsys.readouterr().out)
        assert summary == snapshot["baseline"]
        assert summary["cases"] == sum(summary["actions"].values()) == 20
        assert summary["actions"]["allow"] == measured.overall.allowed
        assert not summary["release_evidence"] and summary["inferences"] == 0
        with patch.context() as change:
            change.setitem(recheck.METRICS, "primary", "allowed")
            with pytest.raises(ValueError):
                recheck.checked(tmp_path, freeze=True)
        patch.setattr(guard_audit, "_decision", lambda _: GuardDecision("skip"))
        with pytest.raises(ValueError):
            recheck.checked(tmp_path)
        assert frozen.read_bytes() == raw

    original = plan_file.read_bytes()
    with monkeypatch.context() as patch:
        patch.setitem(guard.METRICS, "unit", "field")
        with pytest.raises(ValueError):
            guard.checked(tmp_path, freeze=True)
        assert plan_file.read_bytes() == original
    receipt = tmp_path / trace_prompt_run.RUN / "000.json"
    receipt.write_bytes(receipt.read_bytes() + b" ")
    with pytest.raises(ValueError):
        guard.checked(tmp_path)
    assert plan_file.read_bytes() == original
