"""공개 계약 테스트. 판정 기대값을 모의 실행과 분리해서 지정한다."""

import pytest
from consent_review import assess_erasure, invalid_uses

from rule_replay.compare.consent import Event, Proof, report


def e(seq, kind, revision=1, purpose="recommend"):
    return Event(seq=seq, kind=kind, purpose=purpose, revision=revision)


G = e(1, "grant")
W = e(4, "withdraw", 2)
D = Event(seq=9, kind="delete")


@pytest.mark.parametrize(
    ("rows", "violations"),
    [
        ((), ()),
        ((e(3, "blocked"),), ()),
        ((G, e(2, "schedule"), e(3, "dispatch"), W), ()),
        ((G, e(3, "read", 1, "support")), (3,)),
        ((e(3, "withdraw", 4), e(5, "read", 4)), (5,)),
        ((G, e(2, "grant", 3), e(3, "read"), e(5, "read", 3)), (3,)),
        ((G, e(3, "read", 5)), (3,)),
        ((G, W, e(6, "blocked", 8), D, e(11, "blocked")), ()),
        ((G, W, e(5, "reuse"), e(6, "grant", 3), e(7, "dispatch", 3)), (5,)),
        ((G, W, e(5, "grant", 3), e(6, "reuse"), e(7, "read", 3)), (6,)),
        ((G, e(2, "grant", 1, "support"), W, e(5, "read", 1, "support"), e(6, "read")), (6,)),
        ((G, D, e(11, "read"), e(12, "reuse"), e(14, "dispatch")), (11, 12, 14)),
        ((G, e(2, "read"), e(3, "read")), ()),
    ],
)
def test_at_time_of_use(rows, violations):
    assert invalid_uses(rows) == violations


@pytest.mark.parametrize("kind", ["schedule", "read", "reuse", "dispatch"])
def test_each_use_requires_consent(kind):
    assert invalid_uses((e(7, kind),)) == (7,)
    assert invalid_uses((G, W, e(8, kind, 2))) == (8,)


@pytest.mark.parametrize(
    "rows",
    [
        (G, e(1, "read")),
        (W, G),
        (G, e(2, "grant")),
        (G, e(2, "withdraw")),
        (G, W, e(6, "grant", 1)),
        (D, D.model_copy(update={"seq": 10})),
        (D, e(11, "grant", 5)),
        (D, e(12, "withdraw", 5, "support")),
        (e(1, "read"), G),
    ],
)
def test_inconsistent_history(rows):
    with pytest.raises(ValueError):
        invalid_uses(rows)


CLEAR = Proof(
    source="clear",
    index="clear",
    cache="clear",
    queue="clear",
    search="clear",
    replay="clear",
    restore="clear",
    provider="clear",
)


@pytest.mark.parametrize("path", tuple(Proof.model_fields))
def test_every_path_is_required(path):
    assert assess_erasure(CLEAR.model_copy(update={path: "present"})) == "violation"
    assert assess_erasure(CLEAR.model_copy(update={path: "unknown"})) == "unknown"


@pytest.mark.parametrize(
    ("proof", "expected"),
    [
        (CLEAR, "verified"),
        (CLEAR.model_copy(update={"provider": "unknown", "restore": "present"}), "violation"),
        (CLEAR.model_copy(update={"search": "unknown", "cache": "present"}), "violation"),
        (CLEAR.model_copy(update={"source": "unknown", "replay": "unknown"}), "unknown"),
    ],
)
def test_proof_priority(proof, expected):
    assert assess_erasure(proof) == expected


@pytest.fixture(scope="module")
def runs():
    return {r.mode: r for r in report().runs}


@pytest.mark.parametrize(
    ("mode", "violations", "erasure"),
    [
        ("guarded", (), "verified"),
        ("late_read", (6,), "verified"),
        ("late_send", (6,), "verified"),
        ("old_job", (7,), "verified"),
        ("cache", (6,), "violation"),
        ("replay", (), "violation"),
        ("restore", (), "violation"),
        ("pending", (), "unknown"),
        ("cancelled", (), "verified"),
    ],
)
def test_demo_evidence(runs, mode, violations, erasure):
    run = runs[mode]
    assert invalid_uses(run.events) == violations
    assert assess_erasure(run.proof) == erasure
