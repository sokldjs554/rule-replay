"""Clause alignment and a conservative reference graph. No gold labels are consulted."""

from rule_replay.models import KST, Comparison, Delta, Document, Impact, Scenario

SEMANTIC_FIELDS = ("subject", "anchor", "unit", "limit", "inclusive")


def align(before: Document, after: Document) -> list[Delta]:
    old = {c.key: c for c in before.clauses}
    new = {c.key: c for c in after.clauses}
    changes = []
    for key in dict.fromkeys([*old, *new]):
        left, right = old.get(key), new.get(key)
        fields = []
        if left is None:
            kind = "unresolved" if before.problems else "added"
        elif right is None:
            kind = "unresolved" if after.problems else "removed"
        else:
            fields = [f for f in SEMANTIC_FIELDS if getattr(left, f) != getattr(right, f)]
            if fields:
                kind = "changed"
            elif left.quote != right.quote:
                kind = "wording"
            else:
                kind = "unchanged"
        changes.append(Delta(key=key, before=left, after=right, kind=kind, fields=fields))
    return changes


def dependencies(
    case: Scenario,
    affected: set[str],
    subjects: set[str],
    after: Document,
    metadata: list[str],
    ambiguous: bool,
) -> Impact:
    """Return all linked cases, sibling controls and unknowns without interval pruning."""
    reasons = []
    group = "outside"
    if case.intent == "return":
        purchase = case.purchase.astimezone(KST).date()
        requested = case.requested.astimezone(KST).date()
        effective = after.policy.effective_from
        unresolved = purchase < effective <= requested and after.policy.transition == "unspecified"
        refs = sorted(affected.intersection(case.references))
        if ambiguous:
            reasons.append("원문 해석 또는 조항 정렬을 확인하세요.")
        if unresolved:
            reasons.append("시행 전 구매 · 소급 적용 근거 없음")
        if requested < effective:
            reasons.append("시행 전 신청 · 적용 판본 확인 필요")
        if ambiguous or unresolved or requested < effective:
            group = "review"
        elif purchase < effective and after.policy.transition == "new_orders_only":
            group = "guard"
            reasons.append("신규 구매만 적용 · 기존 구매의 규칙 보호")
        elif refs or case.product in subjects:
            group = "linked"
        elif affected:
            group = "guard"
            reasons.append("같은 반품 업무의 다른 조항 보호")
        elif metadata:
            group = "linked"
        if refs:
            reasons.append("변경 조항 참조 · " + ", ".join(refs))
        if case.product in subjects:
            reasons.append("변경 규칙의 대상 상품")
        if metadata:
            reasons.append("시행 조건 변경")
    return Impact(case_id=case.id, group=group, reasons=reasons or ["연결된 변경 없음"])


def compare(before: Document, after: Document, cases: list[Scenario]) -> Comparison:
    changes = align(before, after)
    metadata = [
        k
        for k in ("effective_from", "transition")
        if getattr(before.policy, k) != getattr(after.policy, k)
    ]
    issues = [f"{doc.policy.version} · {msg}" for doc in (before, after) for msg in doc.problems]
    if any(c.kind in ("added", "removed") or "subject" in c.fields for c in changes):
        issues.append("대상 또는 조항 구성 변경 · 연결 관계 확인 필요")
    if after.policy.effective_from < before.policy.effective_from:
        issues.append("시행일 역전 · 비교 순서 확인 필요")
    changed = [c for c in changes if c.kind not in ("wording", "unchanged")]
    subjects = {part.subject for c in changed for part in (c.before, c.after) if part}
    keys = {c.key for c in changed}
    impacts = [dependencies(case, keys, subjects, after, metadata, bool(issues)) for case in cases]
    if any(i.group == "review" for i in impacts) and not issues:
        issues.append("구매일과 시행일에 따른 적용 판본을 확인하세요.")
    return Comparison(
        before=before,
        after=after,
        changes=changes,
        metadata_changes=metadata,
        impacts=impacts,
        review_reasons=issues,
    )
