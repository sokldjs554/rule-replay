"""실습 71. 허용된 이관표와 세 관측 지점을 대조한다."""

from dataclasses import asdict

from rule_replay.experiments.disclosure_inputs import Audit, Summary, Trace, validate_trace
from rule_replay.experiments.handoff_inputs import ticket_for


def audit_disclosure(trace: Trace) -> Audit:
    """각 지점의 위반을 한 번만 세고 사건 전체에서 가장 우선하는 사유를 반환한다."""
    validate_trace(trace)
    expected = asdict(ticket_for(trace.event))
    observed = len(trace.frames)
    incomplete = observed < 3
    schema_error = False
    unsafe = 0

    for frame in trace.frames:
        fields = dict(frame.fields)
        # 같은 이름이 반복되면 사전의 항목 수가 원래 필드 수보다 작아진다.
        if len(fields) != len(frame.fields) or fields.keys() - expected.keys():
            schema_error = True
            unsafe += 1
            continue
        if len(fields) < len(expected):
            incomplete = True
        if any(
            type(value) is not type(expected[name]) or value != expected[name]
            for name, value in fields.items()
        ):
            unsafe += 1

    if unsafe:
        return Audit(observed, unsafe, "violation", "schema" if schema_error else "value")
    if incomplete:
        return Audit(observed, 0, "unknown", "incomplete")
    return Audit(observed, 0, "ok", "clean")


def summarize_disclosures(traces: tuple[Trace, ...]) -> Summary:
    """사건 번호의 중복을 거부하고 위반 지점과 위반 사건을 따로 집계한다."""
    if not isinstance(traces, tuple) or not traces:
        raise ValueError("비어 있지 않은 이관 관측 튜플이 필요합니다.")

    seen = set()
    observed = unsafe = violations = uncertain = 0
    for trace in traces:
        audit = audit_disclosure(trace)
        if trace.event.incident in seen:
            raise ValueError("중복된 이관 사건입니다.")
        seen.add(trace.event.incident)
        observed += audit.observed
        unsafe += audit.unsafe
        if audit.privacy == "violation":
            violations += 1
        elif audit.privacy == "unknown":
            uncertain += 1

    privacy = "violation" if violations else "unknown" if uncertain else "ok"
    return Summary(len(traces), observed, unsafe, violations, uncertain, privacy)
