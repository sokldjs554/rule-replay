from dataclasses import replace

from agreement import Agreement, measure


def test_skewed_marginals():
    # 두 사람 모두 20건 중 19건을 승인했지만 거절한 사례는 서로 다르다.
    left = {f"R{i:02d}": "승인" for i in range(20)}
    right = left.copy()
    left["R19"] = "거절"
    right["R00"] = "거절"
    assert measure(left, right) == Agreement(20, 0, 0.9, 0.905, -1 / 19, ("R00", "R19"))


def test_missing_does_not_change_kappa():
    # 한쪽만 판정한 사례는 누락 수에만 반영하고 판정별 비율에서 제외한다.
    left = {"A": "승인", "B": "거절", "C": "검토"}
    right = {"A": "승인", "B": "검토", "C": "검토"}
    baseline = measure(left, right)
    left.update({"D": "승인", "E": None})
    right.update({"E": "거절", "F": "검토"})
    assert measure(left, right) == replace(baseline, missing=3)
