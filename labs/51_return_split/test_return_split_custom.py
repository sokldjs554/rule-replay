"""반복 글자 쌍과 간접 연결에 대한 경계 검사."""

from return_split import compare_orders, screen_pool

from rule_replay.holdout.return_pool import Link, Sample, Screening


def test_unicode_and_repeated_pairs():
    old = Sample("Echo91", "history", "paper", None, "Ｑz_ｑＺq！")
    new = Sample("Echo92", "candidate", "ink", None, "zQz")
    assert compare_orders(new, old) == Link("Echo91", "Echo92", (), 2, 4)
    alias = Sample("Echo93", "candidate", "pen", None, "qzqzq")
    assert compare_orders(old, alias) == Link("Echo91", "Echo93", ("text",), 2, 4)

    a = Sample("Tea71", "history", "leaf", None, "녹차반품문의")
    b = Sample("Tea72", "candidate", "mint", None, "녹차반품문자")
    link = Link("Tea71", "Tea72", (), 4, 10)
    assert screen_pool((a, b), 80) == Screening(
        (), ("Tea72",), (), (("Tea71", "Tea72"),), (link,), "review"
    )
    assert screen_pool((a, b), 81) == Screening((), (), ("Tea72",), (), (), "eligible")


def test_mixed_chain_and_clean_order():
    rows = (
        Sample("Oak91", "history", "oak", None, "책상교환"),
        Sample("Oak92", "candidate", "oak", None, "원목의자반품가능해요"),
        Sample("Oak93", "candidate", "ash", None, "원목의자반품가능해유"),
        Sample("Oak94", "candidate", "pine", None, "커튼배송지변경"),
    )
    expected = Screening(
        ("Oak92",),
        ("Oak93",),
        ("Oak94",),
        (("Oak91", "Oak92", "Oak93"),),
        (Link("Oak91", "Oak92", ("family",), 0, 12), Link("Oak92", "Oak93", (), 8, 18)),
        "blocked",
    )
    assert screen_pool(rows) == expected
    assert screen_pool(rows[::-1]) == expected
