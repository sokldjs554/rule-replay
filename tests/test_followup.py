"""Follow-up forms may narrow a review, never replace the original submissions."""

import json
import sys
from zipfile import ZipFile

import pytest

from rule_replay.holdout import followup, freeze, offline, packet
from rule_replay.registry.storage import get


@pytest.fixture
def flagged(draft):
    p, a, b = draft
    first, second, *_ = a.votes
    a.votes[first] = a.votes[first].model_copy(update={"neighbor": "related"})
    a.votes[second] = a.votes[second].model_copy(update={"neighbor": "uncertain"})
    vote = b.votes[first]
    b.votes[first] = vote.model_copy(update={"new": "승인" if vote.new != "승인" else "거절"})
    note = followup.Clarification(
        draft=a.draft,
        seat=a.seat,
        confirmed=True,
        source=followup.fingerprint(a),
        reason="서로 다른 주문번호로 확인",
        answers={first: "independent", second: "independent"},
    )
    ruling = followup.Decisions(
        draft=a.draft,
        seat="arbiter",
        reviewer="third",
        source=followup.assignment(a, b),
        confirmed=True,
        answers={
            first: followup.Decision(
                outcomes={"new": vote.new},
                basis="합성 사례의 날짜를 확인함",
                neighbor="independent",
            )
        },
    )
    return p, a, b, note, ruling


def test_no_leakage_and_no_rework(engine, flagged, tmp_path):
    p, a, b, note, ruling = flagged
    for name, model in (("packet", p), ("a", a), ("b", b)):
        packet.write(tmp_path / f"{name}.json", model.model_dump(mode="json"))
    with engine.connect() as conn:
        files = offline.publish_followup(conn, tmp_path)
        with pytest.raises(FileExistsError):
            offline.publish_followup(conn, tmp_path)
    assert {path.stem for path in files.iterdir()} == {
        "Rule-Replay-Compare-A",
        "Rule-Replay-Arbiter",
    }
    for path in files.iterdir():
        with ZipFile(path) as archive:
            text = archive.read(path.stem + ".html").decode()
        assert all(word not in text for word in [a.reviewer, b.reviewer, "테스트용 합성 의견"])
        data = json.loads(text.split('type="application/json">')[1].split("</script>")[0])
        assert "votes" not in data
        if data["task"] == "clarify":
            assert data["source"] == note.source
            assert {c["id"] for c in data["cases"]} == set(note.answers)
            assert all(
                set(c) == {"id", "number", "question", "neighbor", "dates", "comparison_dates"}
                for c in data["cases"]
            )
        else:
            assert data["source"] == ruling.source
            assert len(data["cases"]) == 1 and data["cases"][0]["fields"] == ["new"]


@pytest.mark.parametrize("relation", ["related", "uncertain"])
def test_relationship_holds_before_scoring(engine, flagged, monkeypatch, relation):
    p, a, b, note, ruling = flagged
    key = next(iter(note.answers))
    note.answers[key] = relation
    status = followup.status(a, b, [note])
    assert status["blocked_pairs"] == 1
    assert status["insufficient_evidence"] == int(relation == "uncertain")
    assert status["possible_duplicates"] == int(relation == "related")
    monkeypatch.setattr(freeze.splits, "reserve", lambda *_: pytest.fail("must not reserve"))
    with engine.begin() as c, pytest.raises(ValueError, match="hold"):
        freeze.freeze(c, p, a, b, clarifications=[note], decisions=ruling)


def test_reject_scope_changes_and_stale_files(flagged):
    p, a, b, note, ruling = flagged
    key = next(iter(ruling.answers))
    for patch in (
        {"seat": "b"},
        {"source": "0" * 64},
        {"draft": "0" * 64},
        {"answers": {}},
        {"answers": {k: "independent" for k in a.votes}},
    ):
        with pytest.raises(ValueError):
            followup.status(a, b, [note.model_copy(update=patch)])
    for patch in (
        {"reviewer": a.reviewer.upper()},
        {"draft": "0" * 64},
        {"source": "0" * 64},
        {"answers": {}},
    ):
        with pytest.raises(ValueError):
            followup.resolve(a, b, ruling.model_copy(update=patch))
    with pytest.raises(ValueError):
        followup.status(a, b, [note, note])
    for model in [note, ruling]:
        for patch in ({"confirmed": False}, {"confirmed": "true"}, {"votes": {}}):
            with pytest.raises(ValueError):
                type(model).model_validate(model.model_dump() | patch)
    ruling.answers[key].outcomes["old"] = "검토"
    with pytest.raises(ValueError, match="policy scope"):
        followup.resolve(a, b, ruling)
    legacy = freeze.Sheet(
        seat="arbiter",
        draft=a.draft,
        reviewer="third",
        votes={key: b.votes[key].model_copy(update={"old": "검토"})},
    )
    with pytest.raises(ValueError, match="agreed"):
        freeze.reconcile(p, a, b, legacy, clarifications=[note])
    a.votes[key] = a.votes[key].model_copy(update={"basis": "근거만 달라져도 새로운 검토표"})
    with pytest.raises(ValueError, match="original ballot"):
        followup.status(a, b, [note])
    with pytest.raises(ValueError, match="original ballots"):
        followup.resolve(a, b, ruling)


def test_cli_preserves_pre_adjudication_counts(engine, flagged, tmp_path, monkeypatch, capsys):
    p, a, b, note, ruling = flagged
    for name, model in (
        ("packet", p),
        ("a", a),
        ("b", b),
        ("clarify-a", note),
        ("decisions", ruling),
    ):
        packet.write(tmp_path / f"{name}.json", model.model_dump(mode="json"))
    original = [followup.fingerprint(x) for x in (a, b)]
    monkeypatch.setenv("DATABASE_URL", str(engine.url))

    def invoke(*args):
        monkeypatch.setattr(sys, "argv", ["freeze", str(tmp_path), *args])
        status = freeze.main()
        return status, capsys.readouterr().out

    status, body = invoke("--review-status", "--clarified")
    assert status == 0
    summary = json.loads(body)
    assert summary["original"] == {
        "possible_duplicates": 1,
        "insufficient_evidence": 1,
        "blocked_pairs": 2,
        "policy_disputes": 1,
        "disputed_fields": 1,
    }
    assert summary["current"]["blocked_pairs"] == 0
    assert invoke("--decisions")[0] == 2
    assert invoke("--clarified")[0] == 2
    status, body = invoke("--clarified", "--decisions")
    assert status == 0
    with engine.connect() as conn:
        saved = get(conn, "holdout", json.loads(body)["id"])
    assert saved["ballots"][:2] == original
    assert saved["agreement"] == freeze.agreement_report(p, a, b)
    assert saved["review"] == summary["original"]
    assert saved["resolved_review"] == summary["current"]
    assert saved["clarifications"] == [followup.fingerprint(note)]
    assert saved["decisions"] == followup.fingerprint(ruling)
    assert note.reason not in str(saved)


def test_multiple_relationship_flags_cannot_cancel_each_other(flagged):
    p, a, b, note, _ = flagged
    key = next(iter(note.answers))
    b.votes[key] = b.votes[key].model_copy(update={"neighbor": "uncertain"})
    status = followup.status(a, b)
    assert status["possible_duplicates"] == 1 and status["insufficient_evidence"] == 2
    assert status["blocked_pairs"] == 2
    assert followup.status(a, b, [note])["blocked_pairs"] == 1
    with pytest.raises(ValueError, match="hold"):
        freeze.reconcile(p, a, b, None, clarifications=[note])


def test_both_versions_disputed_and_arbiter_abstains(flagged):
    p, a, b, note, ruling = flagged
    key = next(iter(ruling.answers))
    b.votes[key] = b.votes[key].model_copy(update={"old": "검토"})
    decision = ruling.answers[key]
    changed = ruling.model_copy(update={"source": followup.assignment(a, b)})
    with pytest.raises(ValueError, match="policy scope"):
        followup.resolve(a, b, changed)
    decision.outcomes["old"] = a.votes[key].old
    changed.answers[key] = decision.model_copy(update={"neighbor": "uncertain"})
    votes = followup.resolve(a, b, changed)
    arbiter = freeze.Sheet(draft=a.draft, seat="arbiter", reviewer="third", votes=votes)
    with pytest.raises(ValueError, match="Unresolved"):
        freeze.reconcile(p, a, b, arbiter, clarifications=[note])
