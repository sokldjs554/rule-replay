from trace_overlap import Pair, lcs_length, review_pairs

from rule_replay.holdout.traces import Trace


def test_repeated_delivery_and_reordered_events():
    left = ("예약", "알림", "취소", "알림", "확인")
    right = ("예약", "알림", "알림", "취소", "확인")
    assert lcs_length(left, right) == 4
    assert lcs_length(right, left) == 4


def test_threshold_tie_and_unrelated_domain():
    events = ("요청", "조회", "저장", "확인")
    rows = (
        Trace(
            id="T9",
            domain="travel",
            split="calibration",
            family="F9",
            tokens=("요청", "검사", "저장", "확인"),
        ),
        Trace(id="T5", domain="travel", split="dev", family="F5", tokens=events),
        Trace(id="C7", domain="consent", split="locked", family="F7", tokens=events),
        Trace(
            id="T2",
            domain="travel",
            split="calibration",
            family="F2",
            tokens=("요청", "조회", "발송", "확인"),
        ),
    )
    assert review_pairs(rows, 75) == (Pair("T2", "T5", 3, 8), Pair("T5", "T9", 3, 8))
    assert review_pairs(rows, 76) == ()
