"""Prepare versioned synthetic inputs without loading the independent oracle."""

import json

from selection import Candidate, select_cases

from rule_replay.models import KST, Policy, Scenario
from rule_replay.policy.analysis import compare
from rule_replay.policy.document import parse
from rule_replay.policy.window import Change
from rule_replay.store import data_file


def demo_inputs() -> tuple[Change, tuple[Candidate, ...]]:
    before, after = [parse(Policy.model_validate_json(data_file(v))) for v in ("v7", "v8")]
    cases = [Scenario.model_validate(row) for row in json.loads(data_file("cases"))]
    diff = compare(before, after, cases)
    delta = next(item for item in diff.changes if item.key == "standard")
    if (
        delta.window_change is None
        or delta.after is None
        or delta.after.unit != "calendar_day"
        or delta.after.anchor != "purchase"
    ):
        raise ValueError("실습 데이터는 구매일 기준 일 단위 정책이어야 합니다.")
    groups = {item.case_id: item.group for item in diff.impacts}
    rows = []
    for case in cases:
        day = None
        if case.product == delta.after.subject and case.intent == "return":
            day = (
                case.requested.astimezone(KST).date() - case.purchase.astimezone(KST).date()
            ).days
        rows.append(Candidate(case.id, groups[case.id], day))
    return delta.window_change, tuple(rows)


if __name__ == "__main__":
    change, candidates = demo_inputs()
    print(change, *candidates, sep="\n")
    print(select_cases(change, candidates))
