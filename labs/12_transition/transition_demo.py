"""Show the current sandbox and two clause-level decisions on synthetic orders."""

from datetime import timedelta

from rule_replay.compare.sandbox import decide
from rule_replay.experiments.transition import Order, evaluate_windows, standard
from rule_replay.models import Document, Policy
from rule_replay.policy.document import parse
from rule_replay.policy.transition import TransitionInput, resolve_transition
from rule_replay.store import data_file


def load_policy(version: str) -> Document:
    doc = parse(Policy.model_validate_json(data_file(version)))
    if doc.problems:
        raise ValueError(doc.problems)
    return doc


def examples() -> list[tuple[int, TransitionInput, str]]:
    old, new = load_policy("v7"), load_policy("v8")
    purchase = new.policy.effective_from - timedelta(days=1)
    rows = []
    for days in (7, 8, 14, 15):
        order = Order(purchased_on=purchase, requested_on=purchase + timedelta(days=days))
        case = order.scenario()
        inputs = evaluate_windows(case, old, new)
        rows.append((days, inputs, decide(case, new, standard(new))))
    return rows


if __name__ == "__main__":
    print("구매 후 | 구판 기한 | 신판 기한 | 현재 샌드박스 | 실습 결과")
    for days, case, current in examples():
        result = resolve_transition(case)
        label = f"{result.outcome} · {result.candidates} · {result.reason}"
        print(f"{days:>5}일 | {case.old}      | {case.new}      | {current}          | {label}")
