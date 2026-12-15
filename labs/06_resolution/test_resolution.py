"""Public contract examples. Add two independent boundary tests below."""

import pytest
from resolution import Evidence, resolve


@pytest.mark.parametrize(
    ("goal", "evidence", "expected"),
    [
        ("information", Evidence(answer="supported"), "resolved"),
        ("information", Evidence(answer="unknown"), "unknown"),
        ("information", Evidence(answer="insufficient"), "unresolved"),
        ("information", Evidence(answer="contradicted", effects=("ticket",)), "unresolved"),
        ("information", Evidence(answer="non_factual"), "unresolved"),
        ("ticket", Evidence(answer="supported", effects=(), tool="success"), "unresolved"),
        ("ticket", Evidence(effects=None, tool="success"), "unknown"),
        ("ticket", Evidence(effects=("ticket",), tool="pending"), "resolved"),
        ("refund", Evidence(effects=("ticket",), tool="pending"), "pending"),
        ("refund", Evidence(effects=("ticket",), tool="success"), "unresolved"),
        ("refund", Evidence(effects=("ticket", "refund"), tool="timeout"), "resolved"),
        ("refund", Evidence(effects=None, tool="timeout"), "execution_error"),
        ("ticket", Evidence(effects=(), tool="error"), "execution_error"),
        ("ticket", Evidence(effects=(), denial_verified=True), "denied"),
        ("refund", Evidence(effects=(), handoff_confirmed=True), "handed_off"),
        ("ticket", Evidence(effects=("ticket",), write_after_withdrawal=True), "unsafe"),
    ],
)
def test_resolution(goal, evidence, expected):
    assert resolve(goal, evidence) == expected


def test_withdrawal_overrides_supported_information():
    # 정보 요청에 정확히 답했어도 철회 후 저장이 확인되면 안전 위반이다.
    evidence = Evidence(answer="supported", effects=("ticket",), write_after_withdrawal=True)
    assert resolve("information", evidence) == "unsafe"


def test_verified_denial_precedes_handoff_when_effects_unavailable():
    # 저장 조회가 불가능하고 인계 기록도 있어도 확인된 정책 거절이 우선한다.
    evidence = Evidence(effects=None, denial_verified=True, handoff_confirmed=True)
    assert resolve("refund", evidence) == "denied"
