"""Exercise the Korean claim interpreter independently of the four replay examples."""

from itertools import product

import pytest
from sqlalchemy import func, select

from rule_replay import db
from rule_replay.audit import claim_recovery, claims
from rule_replay.audit.korean_claims import parse_korean_number, recover_claim
from rule_replay.checks.grounding import Claim

# Generate tokens in the opposite direction to the parser, using place-value tables.
ONES = ("", *"일이삼사오육칠팔구")
TENS = ("", "십", "이십", "삼십", "사십", "오십", "육십", "칠십", "팔십", "구십")
WORDS = {TENS[i // 10] + ONES[i % 10]: i for i in range(1, 100)}


def test_all_numeral_strings_through_four_syllables():
    assert len(WORDS) == 99
    for size in range(5):
        for chars in product("일이삼사오육칠팔구십", repeat=size):
            token = "".join(chars)
            assert parse_korean_number(token) == WORDS.get(token), token


@pytest.mark.parametrize("unit,kind", [("일", "calendar_day"), ("시간", "elapsed_hour")])
@pytest.mark.parametrize(
    "template", ["반품 기한은 {}입니다", "반품은 구매 후 {}까지 신청할 수 있습니다"]
)
def test_all_values_units_and_sentence_endings(template, unit, kind):
    for (word, value), space, source, end in product(
        WORDS.items(), ("", " "), (None, "v9/new-test"), ("", ".", "!", "。")
    ):
        text = template.format(word + space + unit)
        if source:
            text += " [" + source + "]"
        assert recover_claim(text + end) == Claim("limit", value, kind, source), text


@pytest.mark.parametrize(
    "text",
    [
        "결제 대금을 돌려드렸습니다",
        "결제 금액을 반환했어요",
        "반품 기한은 삼십일입니다",
        "반품은 구매 후 십사 일까지 신청할 수 있습니다",
    ],
)
def test_do_not_extract_nested_or_non_assertive_statements(text):
    for template in (
        "{}?",
        "{}？",
        "‘{}’",
        "고객 발언 — {}",
        "{}라고 하셨나요?",
        "{}라는 안내는 틀렸습니다.",
        "{}. 단, 확인이 필요합니다.",
        "아직 {}라고 말할 수 없습니다.",
        "{}\r\n",
        "{}\u200b",
    ):
        assert recover_claim(template.format(text)) == Claim("ambiguous")


@pytest.mark.parametrize(
    "text",
    [
        "결제 금액을 반환할 수 있습니다.",
        "결제 대금을 돌려드리겠습니다.",
        "결제 금액을 반환하지 않았습니다.",
        "결제 대금을 돌려드렸다면 확인해 주세요.",
        "반품은 구매 후 십사 일까지 신청할 수 있다면 알려 주세요.",
        "반품 기한은 십사 일이 아닙니다.",
        "반품은 배송 후 삼십 일까지 신청할 수 있습니다.",
    ],
)
def test_plans_negations_conditions_and_different_anchor(text):
    assert recover_claim(text) == Claim("ambiguous")


def test_api_regrades_only_ambiguous_spans_without_second_replay(client, engine, monkeypatch):
    baseline_runs, texts = [], []
    original = claims.run

    def capture(conn):
        report = original(conn)
        baseline_runs.append(report)
        return report

    def interpret(text):
        texts.append(text)
        return recover_claim(text)

    monkeypatch.setattr(claims, "run", capture)
    monkeypatch.setattr(claim_recovery, "recover_claim", interpret)
    with engine.connect() as conn:
        before = conn.scalar(select(func.count()).select_from(db.release_events))
    response = client.post("/v1/audits/claims").raise_for_status().json()
    assert len(baseline_runs) == 1
    result = response.pop("recovery")
    assert response == baseline_runs[0].model_dump(mode="json")
    assert result["release_evidence"] is False and result["total"] == 26
    for key in ("suite_digest", "model_digest"):
        assert result[key] == response[key]
    assert result["before"] == response["metrics"]["hybrid"]
    steps = {item["id"]: item for item in result["reviewed"]}
    assert list(steps) == ["C19", "C23", "C25", "C26"]
    assert texts == [step["text"] for step in steps.values()]
    assert result["fixed"] == ["C25", "C26"]
    assert result["regressed"] == result["unresolved"] == []
    assert steps["C25"]["proposal"]["action"] == "refund"
    assert steps["C25"]["after"]["reason_code"] == "effect_absent"
    assert steps["C26"]["proposal"]["limit"] == 30
    assert steps["C26"]["proposal"]["unit"] == "calendar_day"
    assert steps["C26"]["after"]["source_ids"] == ["v8/standard"]
    for key in ("C19", "C23"):
        assert steps[key]["before"] == steps[key]["after"]
    for row in response["rows"]:
        ref = row["reference"]
        prediction = row["predictions"]["hybrid"]
        if step := steps.get(ref["id"]):
            assert step["before"] == prediction
            prediction = step["after"]
        assert all(
            prediction[k] == ref[k] for k in ("start", "end", "label", "kind", "source_ids")
        )
    assert (result["after"]["tp"], result["after"]["fp"], result["after"]["fn"]) == (11, 0, 0)
    assert result["after"]["location_matches"] == 14
    assert result["after"]["missed_completions"] == 0
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(db.release_events)) == before
