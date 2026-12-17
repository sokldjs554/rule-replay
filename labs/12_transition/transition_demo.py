"""Show the current sandbox and two clause-level decisions on synthetic orders."""

from datetime import datetime, time, timedelta

from transition import TransitionInput, resolve_transition

from rule_replay.compare.sandbox import decide
from rule_replay.models import KST, Document, Policy, Scenario
from rule_replay.policy.document import parse
from rule_replay.store import data_file


def load_policy(version: str) -> Document:
    doc = parse(Policy.model_validate_json(data_file(version)))
    if doc.problems:
        raise ValueError(doc.problems)
    return doc


def examples() -> list[tuple[int, TransitionInput, str]]:
    old, new = load_policy("v7"), load_policy("v8")
    # Evaluate the new window under an explicit assumption only on an in-memory copy.
    assumed = parse(new.policy.model_copy(update={"transition": "existing_orders"}))
    old_rule = next(c for c in old.clauses if c.key == "standard")
    new_rule = next(c for c in new.clauses if c.key == "standard")
    purchase = datetime.combine(new.policy.effective_from, time(0, 0), KST) - timedelta(days=1)
    rows = []
    for days in (7, 8, 14, 15):
        order = Scenario(
            id=f"lab12-{days}",
            family="lab12",
            title="일반 상품 반품",
            intent="return",
            product="general",
            question="반품할 수 있나요?",
            references=["standard"],
            purchase=purchase,
            receipt=purchase + timedelta(hours=12),
            requested=purchase + timedelta(days=days),
        )
        case = TransitionInput(
            purchased_on=order.purchase.date(),
            requested_on=order.requested.date(),
            effective_on=new.policy.effective_from,
            transition=new.policy.transition,
            old=decide(order, old, old_rule),
            new=decide(order, assumed, new_rule),
        )
        rows.append((days, case, decide(order, new, new_rule)))
    return rows


if __name__ == "__main__":
    print("구매 후 | 구판 기한 | 신판 기한 | 현재 샌드박스 | 실습 결과")
    for days, case, current in examples():
        try:
            result = resolve_transition(case)
        except NotImplementedError:
            label = "미구현"
        else:
            label = f"{result.outcome} · {result.candidates} · {result.reason}"
        print(f"{days:>5}일 | {case.old}      | {case.new}      | {current}          | {label}")
