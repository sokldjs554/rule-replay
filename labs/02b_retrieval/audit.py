"""Reproducible teaching fixture. The search lists are synthetic, not model measurements."""

from retrieval import SOURCE_ORDER, Match, Source, merge_hits

from rule_replay.models import Oracle
from rule_replay.store import data_file

# Fixed retrieval fixture for v7 → v8. Simulates a partial index and a false positive.
HITS: dict[Source, tuple[str, ...]] = {
    "clause": ("R10", "R15", "R05", "R07", "R08"),
    "keyword": ("R15", "R14", "F72", "R08", "R10"),
    "semantic": ("R07", "R10", "R00", "S01"),
    "required": ("R15", "R07", "F72", "F48", "T01"),
}


def report(matches: tuple[Match, ...]) -> None:
    # Labels only become available after selection. This audit is for this fixture alone.
    labels = Oracle.model_validate_json(data_file("oracle")).labels
    selected = {m.case_id for m in matches}
    for title, group in [
        ("직접 변경", [r.case_id for r in labels if r.old != r.new and r.new != "검토"]),
        ("기존 판단 유지", [r.case_id for r in labels if r.old == r.new]),
        ("적용 검토", [r.case_id for r in labels if r.new == "검토"]),
    ]:
        missing = [key for key in group if key not in selected]
        print(title, f"{len(group) - len(missing)}/{len(group)}", "누락", missing)
    print("정답표 밖", sorted(selected.difference(r.case_id for r in labels)))
    for source in SOURCE_ORDER:
        print(source, "단독 기여", [m.case_id for m in matches if m.reasons == (source,)])


if __name__ == "__main__":
    import json

    ids = [c["id"] for c in json.loads(data_file("cases"))]
    matches = merge_hits(ids, HITS)
    for match in matches:
        print(match.case_id, *match.reasons)
    report(matches)
