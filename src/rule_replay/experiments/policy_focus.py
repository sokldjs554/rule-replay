"""Lab 49. Project one relevant clause and commensurate quantities, never the answer."""

from dataclasses import dataclass
from typing import Literal

from rule_replay.models import KST, Policy, Scenario
from rule_replay.policy.document import parse

SYSTEM = """You decide return eligibility. Respond with one JSON object.
If applicability is uncertain, choose 검토.
If applicability is confirmed, compare the two integers in the same unit.
For an inclusive limit: elapsed <= limit means 승인, elapsed > limit means 거절.
For an exclusive limit: elapsed < limit means 승인, elapsed >= limit means 거절.
Examples for a confirmed inclusive limit of 5 days:
elapsed 6 days -> {"decision":"거절"}
elapsed 5 days -> {"decision":"승인"}
elapsed 3 days -> {"decision":"승인"}"""


@dataclass(frozen=True)
class WindowFacts:
    elapsed: int
    limit: int
    unit: Literal["days", "seconds"]
    inclusive: bool
    applicability: Literal["confirmed", "uncertain"]


@dataclass(frozen=True)
class Projection:
    quote: str
    facts: WindowFacts


def project(order: Scenario, policy: Policy) -> Projection:
    """Use one normalization path for both prompt generation and the blind replay."""
    document = parse(policy)
    clauses = [c for c in document.clauses if c.subject == order.product]
    if document.problems or len(clauses) != 1 or order.intent != "return":
        raise ValueError("단일 반품 조항을 특정할 수 없습니다.")
    clause = clauses[0]
    purchase = order.purchase.astimezone(KST).date()
    requested = order.requested.astimezone(KST).date()
    if requested < policy.effective_from or (
        purchase < policy.effective_from and policy.transition == "new_orders_only"
    ):
        raise ValueError("이 판본으로 처리할 수 없는 주문입니다.")
    applicable: Literal["confirmed", "uncertain"] = (
        "uncertain"
        if purchase < policy.effective_from and policy.transition == "unspecified"
        else "confirmed"
    )
    anchor = order.purchase if clause.anchor == "purchase" else order.receipt
    unit: Literal["days", "seconds"]
    if clause.unit == "calendar_day":
        elapsed = (requested - anchor.astimezone(KST).date()).days
        limit, unit = clause.limit, "days"
    else:
        seconds = (order.requested - anchor).total_seconds()
        if not seconds.is_integer():
            raise ValueError("초 미만의 간격은 지원하지 않습니다.")
        elapsed = int(seconds)
        limit, unit = clause.limit * 3600, "seconds"
    return Projection(
        clause.quote, WindowFacts(elapsed, limit, unit, clause.inclusive, applicable)
    )


def prompt(order: Scenario, policy: Policy) -> str:
    projection = project(order, policy)
    facts = projection.facts
    boundary = "inclusive" if facts.inclusive else "exclusive"
    return (
        f"<|im_start|>system\n{SYSTEM}<|im_end|>\n<|im_start|>user\n"
        f"{order.question}\n{projection.quote}\n"
        f"applicability: {facts.applicability}\nlimit: {facts.limit} {facts.unit} ({boundary})\n"
        f"elapsed: {facts.elapsed} {facts.unit}<|im_end|>\n<|im_start|>assistant\n"
    )
