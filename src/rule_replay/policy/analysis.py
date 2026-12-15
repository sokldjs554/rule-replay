"""Clause alignment and a conservative reference graph. No gold labels are consulted."""

from rule_replay.models import KST, Clause, Comparison, Delta, Document, Impact, Scenario
from rule_replay.policy.search import retrieve
from rule_replay.policy.selection import Candidate, Selection, select_cases
from rule_replay.policy.window import Change, Window, compare_windows

SEMANTIC_FIELDS = ("subject", "anchor", "unit", "limit", "inclusive")


def window_of(clause: Clause) -> Window:
    return Window(clause.anchor, clause.unit, clause.limit, clause.inclusive)


def align(before: Document, after: Document) -> list[Delta]:
    old = {c.key: c for c in before.clauses}
    new = {c.key: c for c in after.clauses}
    changes = []
    for key in dict.fromkeys([*old, *new]):
        left, right = old.get(key), new.get(key)
        fields = []
        window_change = None
        if left is None:
            kind = "unresolved" if before.problems else "added"
        elif right is None:
            kind = "unresolved" if after.problems else "removed"
        else:
            fields = [f for f in SEMANTIC_FIELDS if getattr(left, f) != getattr(right, f)]
            if left.subject != right.subject:
                window_change = Change("review")
            elif not (before.problems or after.problems):
                window_change = compare_windows(window_of(left), window_of(right))
            if fields:
                kind = "changed"
                if window_change and window_change.kind == "same":
                    # Dates are discrete. Whole-hour samples alone cannot establish
                    # equivalence between two different elapsed-time cutoffs.
                    if left.unit == "calendar_day":
                        kind = "equivalent"
                    else:
                        window_change = Change("review")
            elif left.quote != right.quote:
                kind = "wording"
            else:
                kind = "unchanged"
        changes.append(
            Delta(
                key=key,
                before=left,
                after=right,
                kind=kind,
                fields=fields,
                window_change=window_change,
            )
        )
    return changes


def dependencies(
    case: Scenario,
    affected: set[str],
    subjects: set[str],
    after: Document,
    metadata: list[str],
    ambiguous: bool,
    review_subjects: set[str],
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
        if case.product in review_subjects:
            reasons.append("기간 비교 기준 확인 필요")
        if ambiguous or unresolved or requested < effective or case.product in review_subjects:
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


def select_impact_cases(
    cases: list[Scenario],
    impacts: list[Impact],
    changed: list[Delta],
    metadata: list[str],
    ambiguous: bool,
) -> tuple[Selection, str | None]:
    """Only prune a single comparable calendar window. Keep independent review decisions."""
    delta = changed[0] if len(changed) == 1 else None
    clause = delta.after if delta else None
    window = delta.window_change if delta else None
    note = None
    if ambiguous:
        note = "조항 또는 시행일을 확인해야 합니다. 관련 사례를 검토 대상으로 유지합니다."
    elif not changed and not metadata:
        window = Change("same")
    elif not changed:
        note = "시행 조건만 변경되어 연결 사례의 적용 판본을 검토해야 합니다."
    elif len(changed) > 1:
        note = "여러 조항이 바뀌어 연결 사례를 개별 검토해야 합니다."
    elif not clause or not window or window.kind == "review":
        note = "기간을 직접 비교할 수 없어 연결 사례를 검토해야 합니다."
    elif clause.unit != "calendar_day":
        note = "시간 단위 변경은 날짜로 환산하지 않습니다. 연결 사례를 검토해야 합니다."

    if note:
        window = Change("review")

    candidates = []
    for case, impact in zip(cases, impacts, strict=True):
        day = None
        if not note and clause and case.product == clause.subject and case.intent == "return":
            anchor = case.purchase if clause.anchor == "purchase" else case.receipt
            day = (case.requested.astimezone(KST).date() - anchor.astimezone(KST).date()).days
        candidates.append(Candidate(case.id, impact.group, day))
    assert window is not None
    return select_cases(window, candidates), note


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
    changed = [c for c in changes if c.kind not in ("wording", "unchanged", "equivalent")]
    subjects = {part.subject for c in changed for part in (c.before, c.after) if part}
    keys = {c.key for c in changed}
    review_subjects = {
        part.subject
        for c in changed
        if c.window_change and c.window_change.kind == "review"
        for part in (c.before, c.after)
        if part
    }
    impacts = [
        dependencies(case, keys, subjects, after, metadata, bool(issues), review_subjects)
        for case in cases
    ]
    selection, note = select_impact_cases(cases, impacts, changed, metadata, bool(issues))
    if review_subjects:
        issues.append("기산 사건, 단위 또는 적용 범위가 달라 직접 비교할 수 없습니다.")
    if any(i.group == "review" for i in impacts) and not issues:
        issues.append("구매일과 시행일에 따른 적용 판본을 확인하세요.")
    return Comparison(
        before=before,
        after=after,
        changes=changes,
        metadata_changes=metadata,
        impacts=impacts,
        selection=selection,
        retrieval=retrieve(cases, changed, selection),
        selection_note=note,
        review_reasons=issues,
    )
