from consent_review import assess_erasure, invalid_uses

from rule_replay.compare.consent import Event, Proof


def test_purpose_and_regrant_are_independent():
    events = (
        Event(seq=101, kind="grant", purpose="recommend", revision=3),
        Event(seq=102, kind="grant", purpose="support", revision=3),
        Event(seq=103, kind="withdraw", purpose="recommend", revision=4),
        Event(seq=104, kind="read", purpose="support", revision=3),
        Event(seq=105, kind="grant", purpose="recommend", revision=5),
        Event(seq=106, kind="reuse", purpose="recommend", revision=3),
        Event(seq=107, kind="dispatch", purpose="recommend", revision=5),
    )
    assert invalid_uses(events) == (106,)


def test_late_read_survives_verified_deletion():
    events = (
        Event(seq=201, kind="grant", purpose="recommend", revision=1),
        Event(seq=205, kind="withdraw", purpose="recommend", revision=2),
        Event(seq=210, kind="read", purpose="recommend", revision=1),
        Event(seq=220, kind="delete"),
    )
    proof = Proof(
        source="clear",
        index="clear",
        cache="clear",
        queue="clear",
        search="clear",
        replay="clear",
        restore="clear",
        provider="clear",
    )
    assert invalid_uses(events) == (210,)
    assert assess_erasure(proof) == "verified"
