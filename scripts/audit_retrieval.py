"""Contrast each search channel with the union on the versioned synthetic demo."""

import json

from rule_replay.models import Oracle, Policy, Scenario
from rule_replay.policy.analysis import compare
from rule_replay.policy.document import parse
from rule_replay.policy.retrieval import SOURCE_ORDER
from rule_replay.store import data_file, validate


def main() -> None:
    before, after = [parse(Policy.model_validate_json(data_file(v))) for v in ("v7", "v8")]
    cases = [Scenario.model_validate(c) for c in json.loads(data_file("cases"))]
    retrieval = compare(before, after, cases).retrieval
    if retrieval.semantic_status != "ready":
        raise ValueError("기본 질문과 일치하는 의미 검색 점수가 필요합니다.")
    oracle = Oracle.model_validate_json(data_file("oracle"))
    validate(before, after, cases, oracle)
    groups = {
        "직접 변경": {r.case_id for r in oracle.labels if r.old != r.new and r.new != "검토"},
        "기존 판단 유지": {r.case_id for r in oracle.labels if r.old == r.new},
        "적용 검토": {r.case_id for r in oracle.labels if r.new == "검토"},
    }
    expected = set.union(*groups.values())
    print("기본 합성 데이터 · 정답표", oracle.revision, oracle.status)
    for channel in (*SOURCE_ORDER, "union"):
        selected = {
            m.case_id for m in retrieval.matches if channel == "union" or channel in m.reasons
        }
        print(
            channel,
            f"{len(selected)}/{len(cases)}",
            *(f"{name} {len(selected & ids)}/{len(ids)}" for name, ids in groups.items()),
        )
        print("  누락", sorted(expected - selected), "정답표 밖", sorted(selected - expected))
        if channel != "union":
            print("  단독 기여", [m.case_id for m in retrieval.matches if m.reasons == (channel,)])


if __name__ == "__main__":
    main()
