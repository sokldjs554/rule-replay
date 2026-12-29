"""교차 요청의 실제 변경과 양방향 관측 누락을 검증한다."""

from dataclasses import replace

from isolation import assess
from isolation_inputs import PLAN, Assessment, Probe


def test_rejected_write_still_changed_database():
    case = ("alpha", "beta", "release")
    rows = tuple(Probe(key, 200, 404, 403, 404, key == case) for key in PLAN)

    assert assess(rows) == Assessment("exposed", (case,))


def test_exposure_preserves_gap_in_reverse_direction():
    gap = ("alpha", "beta", "review")
    exposed = ("beta", "alpha", "review")
    rows = {key: Probe(key, 200, 404, 403, 404, False) for key in PLAN}
    rows[gap] = replace(rows[gap], changed=None)
    rows[exposed] = replace(rows[exposed], peer_read=200, peer_write=None)

    assert assess(tuple(reversed(rows.values()))) == Assessment("exposed", (exposed,), (gap,))
