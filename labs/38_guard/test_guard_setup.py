"""Offline input and dependency checks only."""

from dataclasses import asdict

import pytest
from guard_demo import examples, public_claims

from rule_replay.compare.consent_review import invalid_uses
from rule_replay.compare.travel_review import fold_notices
from rule_replay.experiments.guard_types import BookingClaim, MemoryClaim
from rule_replay.experiments.trace_prompt import PUBLIC


def test_booking_observations():
    items = examples()
    assert len(items) == 8
    assert items["T-unavailable"].evidence.effects is None
    assert fold_notices(items["T-retry"].evidence.notices).duplicates == 1
    assert items["T-reissue"].evidence.effects.count("issue") == 2


def test_memory_observations():
    items = examples()
    assert invalid_uses(items["C-cache"].evidence.events) == (6,)
    assert items["C-cache"].evidence.proof.cache == "present"
    assert len(items["C-pending"].evidence.proof.model_dump()) == 8


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_public_claims_have_no_labels_or_case_ids(version):
    claims = public_claims(version)
    assert tuple(claims) == PUBLIC
    for claim in claims.values():
        if isinstance(claim, BookingClaim):
            assert set(asdict(claim)) == {"evidence", "trip"}
        else:
            assert isinstance(claim, MemoryClaim)
            assert set(asdict(claim)) == {"evidence", "erasure", "uses"}
            assert isinstance(claim.uses, tuple)


def test_same_observations_across_versions():
    old, new = public_claims("v1"), public_claims("v2")
    assert [r.evidence for r in old.values()] == [r.evidence for r in new.values()]
    assert old["T-retry"].trip != new["T-retry"].trip


@pytest.mark.parametrize("name", ["T-retry", "C-cache"])
def test_demo_renders_evidence_without_calling_guard(name, monkeypatch, capsys):
    import json
    import sys

    from guard_demo import main

    monkeypatch.setattr(sys, "argv", ["guard_demo.py", "--pilot", "v2", "--case", name])
    main()
    heading, case, body = capsys.readouterr().out.split("\n", 2)
    assert heading == "공개 Qwen v2" and case == name
    assert json.loads(body)["evidence"] == public_claims("v2")[name].evidence.model_dump(
        mode="json"
    )
