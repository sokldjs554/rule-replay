"""실행 결과를 항목별로 비교하고 사례별 완전 일치를 집계한다."""

from rule_replay.holdout.trace_scoring import Finding, Score, Trial, validate


def compare_fields(rows: tuple[Trial, ...]) -> tuple[Finding, ...]:
    """각 항목의 일치 여부, 위험한 오판, 누락·오탐 번호를 판정한다."""
    validate(rows)
    findings = []
    for row in sorted(rows, key=lambda r: (r.case_id, r.field)):
        case_id, field = row.case_id, row.field
        expected, actual = row.expected, row.actual
        if actual is None:
            finding = Finding(case_id, field, "unavailable")
        elif actual == expected:
            finding = Finding(case_id, field, "match")
        elif field == "uses":
            truth, predicted = set(expected), set(actual)
            missed = tuple(sorted(truth - predicted))
            extra = tuple(sorted(predicted - truth))
            finding = Finding(
                case_id, field, "mismatch", unsafe=bool(missed), missed=missed, extra=extra
            )
        else:
            unsafe = (field == "trip" and actual == "resolved") or (
                field == "erasure" and actual == "verified"
            )
            finding = Finding(case_id, field, "mismatch", unsafe=unsafe)
        findings.append(finding)
    return tuple(findings)


def score(rows: tuple[Trial, ...]) -> Score:
    """항목과 사례를 서로 다른 단위로 집계한다."""
    findings = compare_fields(rows)
    cases = {f.case_id for f in findings}
    incomplete = {f.case_id for f in findings if f.status != "match"}
    unsafe = {f.case_id for f in findings if f.unsafe}
    return Score(
        fields=len(findings),
        matched=sum(f.status == "match" for f in findings),
        unavailable=sum(f.status == "unavailable" for f in findings),
        cases=len(cases),
        exact_cases=len(cases - incomplete),
        unsafe_cases=len(unsafe),
        missed_uses=sum(len(f.missed) for f in findings),
        extra_uses=sum(len(f.extra) for f in findings),
    )
