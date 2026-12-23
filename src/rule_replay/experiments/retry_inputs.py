"""Replay lab 55 responses on demand. Finish every routing decision before reading labels."""

import argparse
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, get_args

from rule_replay.experiments import deadline_inputs, deadline_trial, return_inputs, return_trial
from rule_replay.experiments.policy_focus import WindowFacts, project
from rule_replay.experiments.safeguard import check_prediction
from rule_replay.experiments.safeguard_inputs import Check
from rule_replay.holdout.return_key import Version
from rule_replay.models import Outcome

Ask = Callable[[], Outcome | None]
Router = Callable[[WindowFacts, Outcome | None, Ask], Outcome | None]
Key = tuple[str, Version]


@dataclass(frozen=True)
class Request:
    order_id: str
    version: Version
    facts: WindowFacts
    original: Outcome | None
    assisted: Outcome | None
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class Scored:
    order_id: str
    version: Version
    facts: WindowFacts
    original: Outcome | None
    called: bool
    reply: Outcome | None
    shadow: Outcome | None
    expected: Outcome

    @property
    def baseline(self) -> Check:
        return check_prediction(self.facts, self.original)


@dataclass(frozen=True)
class Counts:
    n: int
    before_correct: int
    after_correct: int
    attempts: int = 0
    missing: int = 0
    recovered: int = 0
    regressed: int = 0
    unsafe: int = 0
    violations: int = 0


@dataclass(frozen=True)
class Report:
    v7: Counts
    v8: Counts
    retried_orders: int
    fully_recovered_orders: int
    decision: Literal["stop", "hold", "retest"]
    release_evidence: Literal[False] = False


@dataclass(frozen=True)
class Replay:
    rows: tuple[Scored, ...]
    extra_input_tokens: int
    extra_output_tokens: int


def _pairs(rows, kind) -> set[Key]:
    if not isinstance(rows, tuple) or not rows:
        raise ValueError("비어 있지 않은 튜플이 필요합니다.")
    keys: set[Key] = set()
    for row in rows:
        if (
            not isinstance(row, kind)
            or not isinstance(row.order_id, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", row.order_id)
            or row.version not in ("v7", "v8")
            or (row.order_id, row.version) in keys
        ):
            raise ValueError("주문 ID, 판본 또는 중복을 확인하세요.")
        check_prediction(row.facts, row.original)
        keys.add((row.order_id, row.version))
    if len(keys) != 2 * len({order for order, _ in keys}):
        raise ValueError("주문마다 두 판본이 필요합니다.")
    return keys


def validate_rows(rows: tuple[Scored, ...]) -> None:
    """Validate structure only. Keep even unsafe actions for the learner's audit."""
    _pairs(rows, Scored)
    for row in rows:
        if (
            type(row.called) is not bool
            or (not row.called and row.reply is not None)
            or row.expected not in get_args(Outcome)
        ):
            raise ValueError("호출 기록 또는 정답을 확인하세요.")
        check_prediction(row.facts, row.reply)
        check_prediction(row.facts, row.shadow)


def _run_one(row: Request, route: Router) -> tuple[bool, Outcome | None, Outcome | None]:
    calls = 0
    closed = False

    def ask() -> Outcome | None:
        nonlocal calls
        calls += 1
        if closed or calls > 1:
            raise ValueError("재질의는 처리 중 한 번만 가능합니다.")
        return row.assisted

    try:
        shadow = route(row.facts, row.original, ask)
    finally:
        closed = True
    if calls > 1 or shadow not in (*get_args(Outcome), None):
        raise ValueError("재질의 횟수 또는 반환값을 확인하세요.")
    return bool(calls), row.assisted if calls else None, shadow


def replay(
    requests: tuple[Request, ...], route: Router, load_key: Callable[[], dict[Key, Outcome]]
) -> Replay:
    keys = _pairs(requests, Request)
    for row in requests:
        check_prediction(row.facts, row.assisted)
        if any(type(n) is not int or n < 0 for n in (row.input_tokens, row.output_tokens)):
            raise ValueError("비교식 입력과 출력의 토큰 수를 확인하세요.")
    traces = tuple(_run_one(row, route) for row in requests)
    labels = load_key()
    if not isinstance(labels, dict) or labels.keys() != keys:
        raise ValueError("정답표 범위가 다릅니다.")
    scored = []
    inputs = outputs = 0
    for row, trace in zip(requests, traces, strict=True):
        key = (row.order_id, row.version)
        scored.append(Scored(*key, row.facts, row.original, *trace, labels[key]))
        if trace[0]:
            inputs += row.input_tokens
            outputs += row.output_tokens
    result = Replay(tuple(scored), inputs, outputs)
    validate_rows(result.rows)
    return result


def load_requests(folder: Path, original: Path, capture: Path) -> tuple[Request, ...]:
    orders, policies = return_trial.inputs(folder)
    source = return_inputs._capture(original)
    frozen = deadline_inputs.read_capture(capture)
    if source != frozen.control:
        raise ValueError("기존 응답과 재실행 결과가 다릅니다.")
    control, assisted = deadline_trial.predict(frozen, orders, policies)
    facts = {(o.id, p.version): project(o.scenario(), p).facts for o in orders for p in policies}
    if len(facts) != 96 or control.keys() != facts.keys() or assisted.keys() != facts.keys():
        raise ValueError("고정한 주문과 판본 범위가 다릅니다.")
    rows = []
    for response in frozen.assisted.responses:
        key = (response.case_id, response.version)
        rows.append(
            Request(
                *key,
                facts[key],
                control[key][0],
                assisted[key][0],
                response.input_tokens,
                response.output_tokens,
            )
        )
    return tuple(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("folder", "original", "capture"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    try:
        rows = load_requests(**vars(args))
    except (ValueError, OSError, RecursionError):
        parser.exit(2, "고정 응답과 입력을 확인하세요.\n")
    print("orders", len({r.order_id for r in rows}), "pairs", len(rows))
    print(
        "original",
        sum(r.original is not None for r in rows),
        "assisted",
        sum(r.assisted is not None for r in rows),
    )


if __name__ == "__main__":
    main()
