"""Public synthetic exercise only. Never load evaluation packets or human ballots."""

from paired import Pair, compare_pairs

EXAMPLE = (
    Pair("A", True, True),
    Pair("B", False, True),
    Pair("C", True, False),
    Pair("D", False, False),
    Pair("E", None, True),
    Pair("F", False, True),
)


if __name__ == "__main__":
    for row in EXAMPLE:
        print(row.family, row.baseline, "→", row.candidate)
    try:
        print(compare_pairs(EXAMPLE))
    except NotImplementedError:
        print("실습 13 · 미구현")
