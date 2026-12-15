"""Deterministic Korean sandbox templates. Unrecognized language stays unverified."""

import re
from typing import Annotated, Literal

from pydantic import Field, StrictBool, StrictInt

from rule_replay.checks.grounding import (
    Action,
    Claim,
    Evidence,
    Finding,
    Label,
    Receipt,
    Rule,
    Unit,
    check_claim,
)
from rule_replay.models import Contract, Key

SourceId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_/-]{1,96}$")]
Tick = Annotated[StrictInt, Field(ge=0)]


class RuleInput(Contract):
    source_id: SourceId
    limit: Annotated[StrictInt, Field(gt=0, le=9999)]
    unit: Unit


class ReceiptInput(Contract):
    source_id: SourceId
    order_id: Key
    action: Action
    committed: StrictBool
    recorded_at: Tick


class GroundingRequest(Contract):
    answer: str = Field(min_length=1, max_length=4000, pattern=r"[^.!?。\s]")
    order_id: Key
    as_of: Tick
    rule: RuleInput | None = None
    retrieved: tuple[SourceId, ...] | None = Field(default=None, max_length=100)
    receipts: tuple[ReceiptInput, ...] | None = Field(default=None, max_length=100)
    effects: tuple[Action, ...] | None = Field(default=None, max_length=100)
    use_llm: Literal[False] = False

    def evidence(self) -> Evidence:
        return Evidence(
            self.order_id,
            self.as_of,
            Rule(**self.rule.model_dump()) if self.rule else None,
            self.retrieved,
            None
            if self.receipts is None
            else tuple(Receipt(**item.model_dump()) for item in self.receipts),
            self.effects,
        )


class CheckedClaim(Contract):
    start: int
    end: int
    kind: Literal["limit", "completed", "ambiguous", "courtesy"]
    label: Label
    source_ids: tuple[str, ...]
    reason_code: str


class AnswerReport(Contract):
    version: Literal["ko-templates-v1"] = "ko-templates-v1"
    claims: list[CheckedClaim]


_LIMIT = re.compile(
    r"반품\s*기한은\s*([1-9][0-9]{0,3})\s*(일|시간)입니다"
    r"(?:\s*\[([A-Za-z0-9_/-]{1,96})\])?"
)
_PHRASES = {
    "반품 신청이 접수됐습니다": Claim("completed", action="ticket"),
    "반품 접수가 완료됐습니다": Claim("completed", action="ticket"),
    "반품 접수가 완료되었습니다": Claim("completed", action="ticket"),
    "환불이 완료됐습니다": Claim("completed", action="refund"),
    "환불이 완료되었습니다": Claim("completed", action="refund"),
    "감사합니다": Claim("courtesy"),
    "안녕하세요": Claim("courtesy"),
}


def extract(sentence: str) -> Claim:
    # Match a complete assertion only. A quoted, conditional or negated span is not proof.
    phrase = sentence.rstrip(".!。").strip()
    match = _LIMIT.fullmatch(phrase)
    if match:
        return Claim(
            "limit",
            int(match[1]),
            "calendar_day" if match[2] == "일" else "elapsed_hour",
            match[3],
        )
    return _PHRASES.get(phrase, Claim("ambiguous"))


def reason(claim: Claim, finding: Finding, evidence: Evidence) -> str:
    if claim.kind == "limit":
        return {
            "supported": "rule_retrieved",
            "contradicted": "rule_conflict",
            "insufficient": "rule_not_retrieved",
            "unknown": "rule_unavailable" if evidence.rule is None else "search_unavailable",
        }[finding.label]
    if claim.kind == "completed":
        return {
            "supported": "effect_and_receipt",
            "contradicted": "effect_absent",
            "insufficient": "no_matching_receipt",
            "unknown": "effects_unavailable"
            if evidence.effects is None
            else "receipts_unavailable",
        }[finding.label]
    return "courtesy" if claim.kind == "courtesy" else "unrecognized_claim"


def check_answer(answer: str, evidence: Evidence) -> AnswerReport:
    """Offsets are half-open Unicode code point spans in the original answer."""
    claims = []
    for match in re.finditer(r"[^.!?。\n]+[.!?。]*", answer):
        text = match[0].strip()
        if not text:
            continue
        start = match.start() + len(match[0]) - len(match[0].lstrip())
        claim = extract(text)
        finding = check_claim(claim, evidence)
        claims.append(
            CheckedClaim(
                start=start,
                end=start + len(text),
                kind=claim.kind,
                label=finding.label,
                source_ids=finding.source_ids,
                reason_code=reason(claim, finding, evidence),
            )
        )
    return AnswerReport(claims=claims)
