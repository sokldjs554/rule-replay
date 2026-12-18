"""One independent, synthetic paired round. No private files or external model calls."""

import json
from itertools import product

import pytest
from fastapi import HTTPException

from rule_replay.experiments.paired import Pair, compare_pairs
from rule_replay.holdout import followup, freeze, offline, packet, paired_review, transition_round
from rule_replay.registry import splits
from rule_replay.registry.storage import events, get


def test_exact_probabilities_by_enumeration():
    # Enumerate all sign assignments instead of reusing the implementation's tail formula.
    for n in range(1, 11):
        differences = [abs(sum(draw)) for draw in product((-1, 1), repeat=n)]
        for improved in range(n + 1):
            rows = tuple(Pair(str(i), i >= improved, i < improved) for i in range(n))
            result = compare_pairs(rows)
            distance = abs(improved - (n - improved))
            assert result.p_exact == sum(d >= distance for d in differences) / len(differences)
            assert result.delta == (2 * improved - n) / n


def save(root, key, model):
    (root / f"{key}.json").write_text(model.model_dump_json(), encoding="utf8")


@pytest.fixture
def submitted(engine, draft, tmp_path):
    def match(items, known):
        return [packet.Match(case_id=item.case.id, other="R10", cosine=0.75) for item in items]

    prior = tmp_path / "previous"
    prior.mkdir()
    save(prior, "packet", draft[0])
    with engine.begin() as conn:
        freeze.freeze(conn, *draft)
        data = transition_round.prepare(conn, [prior], match)
        key = packet.register(conn, data)
    save(tmp_path, "packet", data)
    votes = {}
    for row in data.inputs:
        start, end = transition_round.dates(row.case)
        days = (end - start).days
        # A fixed synthetic reference: permit short orders and deny late orders,
        # keep conflicting pre-effective orders in review.
        new = (
            "승인"
            if days <= 7
            else "거절"
            if days > 14
            else "검토"
            if start.month == 11
            else "승인"
        )
        votes[row.case.id] = dict(
            old="승인" if days <= 7 else "거절",
            new=new,
            clause="standard",
            neighbor="independent",
            basis="합성 테스트 원문",
        )
    sheets = []
    for seat in ("a", "b"):
        sheet = freeze.Sheet(draft=key, seat=seat, reviewer="fixture-" + seat, votes=votes)
        save(tmp_path, seat, sheet)
        sheets.append(sheet)
    return tuple(sheets)


def test_separate_one_shot_results_and_no_release_evidence(
    engine, tmp_path, submitted, monkeypatch
):
    a, b = submitted
    stream = "paired/" + a.draft
    with engine.begin() as conn:
        status = paired_review.review(conn, tmp_path)
        assert not status["scored"] and "locked" not in status
        assert not events(conn, stream)
        report = paired_review.review(conn, tmp_path, score=True)
        assert report["release_evidence"] is False
        assert not events(conn, "holdout/" + a.draft)
        with pytest.raises(HTTPException):
            get(conn, "holdout", events(conn, stream)[0].object_id)
        for split, n, gain in (("calibration", 15, 8), ("locked", 25, 14)):
            group = report[split]
            assert group["total"] == group["matching_tickets"] == group["experiment_passed"] == n
            assert group["baseline_passed"] == n - gain
            assert group["paired"]["improved"] == gain
            assert group["paired"]["regressed"] == 0
            assert group["paired"]["p_exact"] == 2 / (2**gain)
        text = json.dumps(report, ensure_ascii=False)
        assert all(
            token not in text for token in (*a.votes, "합성 테스트 원문", a.reviewer, b.reviewer)
        )
    with engine.begin() as conn:
        monkeypatch.setattr(paired_review, "score_split", lambda *_: pytest.fail("scored twice"))
        assert paired_review.review(conn, tmp_path, score=True) == report
        assert len(events(conn, stream)) == 1
        with pytest.raises(ValueError, match="already"):
            offline.prepare(conn, tmp_path)
        save(tmp_path, "b", b.model_copy(update={"reviewer": "changed"}))
        with pytest.raises(ValueError, match="changed"):
            paired_review.review(conn, tmp_path, score=True)


def test_clarifications_and_scoped_decisions_needed_before_scoring(engine, tmp_path, submitted):
    a, b = submitted
    key = next(iter(a.votes))
    a.votes[key] = a.votes[key].model_copy(update={"neighbor": "uncertain"})
    b.votes[key] = b.votes[key].model_copy(
        update={"new": "승인" if a.votes[key].new != "승인" else "거절"}
    )
    save(tmp_path, "a", a)
    save(tmp_path, "b", b)
    with engine.begin() as conn:
        status = paired_review.review(conn, tmp_path)["review"]
        assert status["blocked_pairs"] == status["policy_disputes"] == 1
        with pytest.raises(ValueError, match="hold"):
            paired_review.review(conn, tmp_path, score=True)
        note = followup.Clarification(
            draft=a.draft,
            seat="a",
            confirmed=True,
            source=followup.fingerprint(a),
            reason="주문과 상품이 다름",
            answers={key: "independent"},
        )
        save(tmp_path, "clarify-a", note)
        with pytest.raises(ValueError, match="Arbiter"):
            paired_review.review(conn, tmp_path, score=True)
        decision = followup.Decisions(
            draft=a.draft,
            seat="arbiter",
            reviewer="third",
            confirmed=True,
            source=followup.assignment(a, b),
            answers={
                key: followup.Decision(
                    outcomes={"new": a.votes[key].new},
                    basis="합성 테스트 판단",
                    neighbor="independent",
                )
            },
        )
        save(tmp_path, "decisions", decision)
        assert paired_review.review(conn, tmp_path, score=True)["disputes"] == 1


def test_changed_predictor_blocks_before_reservation(engine, tmp_path, submitted, monkeypatch):
    monkeypatch.setattr(transition_round, "predictor_digest", lambda: "0" * 64)
    with engine.begin() as conn:
        with pytest.raises(ValueError, match="Predictor"):
            paired_review.review(conn, tmp_path, score=True)
        assert len(events(conn, splits.STREAM)) == 1


def test_scoring_failure_rolls_back_both_splits(engine, tmp_path, submitted, monkeypatch):
    def fail_locked(cases, *args):
        if len(cases) == 25:
            raise RuntimeError("unavailable")
        return {}

    monkeypatch.setattr(paired_review, "score_split", fail_locked)
    with pytest.raises(RuntimeError, match="unavailable"), engine.begin() as conn:
        paired_review.review(conn, tmp_path, score=True)
    with engine.connect() as conn:
        assert len(events(conn, splits.STREAM)) == 1
        assert not events(conn, "paired/" + submitted[0].draft)


def test_audit_needs_completed_round(engine, submitted, tmp_path):
    from rule_replay.holdout import reviewer_audit

    with engine.begin() as conn:
        with pytest.raises(ValueError, match="completed"):
            reviewer_audit.audit(conn, tmp_path)
        assert not events(conn, "paired/" + submitted[0].draft)


def test_audit_replays_without_disputes(engine, submitted, tmp_path, monkeypatch):
    from rule_replay.holdout import reviewer_audit

    with engine.begin() as conn:
        paired_review.review(conn, tmp_path, score=True)
        result = reviewer_audit.audit(conn, tmp_path)
        for split in ("calibration", "locked"):
            group = result[split]
            assert group["disputed"] is None
            sensitivity = group["sensitivity"]
            assert sensitivity["min_changes"] is None
            assert sensitivity["lower"] == sensitivity["delta"] == sensitivity["upper"]
            assert group["a"] == group["b"] == group["final"] == group["agreed"]
        monkeypatch.setattr(transition_round, "predictor_digest", lambda: "changed")
        with pytest.raises(ValueError, match="Predictor"):
            reviewer_audit.audit(conn, tmp_path)


def test_audit_uses_bound_votes_and_reports_aggregates_only(engine, submitted, tmp_path):
    from rule_replay.holdout import reviewer_audit

    a, b = submitted
    data = packet.Packet.model_validate_json((tmp_path / "packet.json").read_bytes())
    # Change just the cases where the two windows agree on pre-effective orders.
    for item in data.inputs:
        start, end = transition_round.dates(item.case)
        if start.month == 11 and (end - start).days not in range(8, 15):
            k = item.case.id
            b.votes[k] = b.votes[k].model_copy(update={"new": "검토"})
    save(tmp_path, "b", b)
    decisions = followup.Decisions(
        draft=a.draft,
        seat="arbiter",
        reviewer="fixture-third",
        confirmed=True,
        source=followup.assignment(a, b),
        answers={
            k: followup.Decision(
                outcomes={"new": a.votes[k].new}, basis="조정용 합성 근거", neighbor="independent"
            )
            for k in followup.disputes(a, b)
        },
    )
    save(tmp_path, "decisions", decisions)
    with engine.begin() as conn:
        saved = paired_review.review(conn, tmp_path, score=True)
        before = [events(conn, name) for name in (splits.STREAM, "paired/" + a.draft)]
        result = reviewer_audit.audit(conn, tmp_path)
        assert result["release_evidence"] is False
        for split, n, changed in (("calibration", 15, 8), ("locked", 25, 14)):
            group = result[split]
            assert group["sensitivity"] == {
                "total": n,
                "delta": changed / n,
                "lower": -changed / n,
                "upper": changed / n,
                "min_changes": changed // 2,
            }
            assert group["final"] == group["a"]
            assert group["final"]["improved"] == group["b"]["regressed"] == changed
            assert group["agreed"]["total"] == n - changed
            assert group["disputed"]["total"] == group["disputed"]["improved"] == changed
        text = json.dumps(result, ensure_ascii=False)
        assert all(
            x not in text
            for x in (
                *a.votes,
                a.reviewer,
                b.reviewer,
                decisions.reviewer,
                "근거",
                "원문",
                a.draft,
            )
        )
        assert before == [events(conn, name) for name in (splits.STREAM, "paired/" + a.draft)]
        assert paired_review.review(conn, tmp_path, score=True) == saved
        key = next(iter(decisions.answers))
        decisions.answers[key] = decisions.answers[key].model_copy(
            update={"basis": "교체한 합성 근거"}
        )
        save(tmp_path, "decisions", decisions)
        with pytest.raises(ValueError, match="changed"):
            reviewer_audit.audit(conn, tmp_path)


def test_equal_reviewer_totals_can_mask_opposite_effects(engine, submitted, tmp_path):
    from rule_replay.holdout import reviewer_audit

    a, b = submitted
    data = packet.Packet.model_validate_json((tmp_path / "packet.json").read_bytes())
    answers = {}
    for item in data.inputs:
        start, end = transition_round.dates(item.case)
        if item.split != "calibration" or start.month != 11 or 8 <= (end - start).days <= 14:
            continue
        key = item.case.id
        answers[key] = followup.Decision(
            outcomes={"new": a.votes[key].new}, basis="합성 조정 근거", neighbor="independent"
        )
        sheet = a if len(answers) % 2 else b
        sheet.votes[key] = sheet.votes[key].model_copy(update={"new": "검토"})
    for sheet in (a, b):
        save(tmp_path, sheet.seat, sheet)
    save(
        tmp_path,
        "decisions",
        followup.Decisions(
            draft=a.draft,
            seat="arbiter",
            reviewer="fixture-third",
            confirmed=True,
            source=followup.assignment(a, b),
            answers=answers,
        ),
    )
    with engine.begin() as conn:
        paired_review.review(conn, tmp_path, score=True)
        report = reviewer_audit.audit(conn, tmp_path)
    group = report["calibration"]
    assert group["a"] == group["b"]
    assert group["a"]["improved"] == group["a"]["regressed"] == 4
    # Reaching the lower bound requires choosing different reviewers per order.
    assert group["sensitivity"]["lower"] == -8 / 15
    assert group["sensitivity"]["min_changes"] == 4
    assert report["locked"]["sensitivity"]["min_changes"] is None
