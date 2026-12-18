"""공개 연습 데이터만 사용한다."""

from sensitivity import Effect, analyze_sensitivity

EXAMPLE = (
    Effect("A", 1, 1, 0),
    Effect("B", 1, -1, 1),
    Effect("C", 1, 1, 1),
    Effect("D", 0, 0, -1),
    Effect("E", 0, 0, 1),
)

if __name__ == "__main__":
    print("주문군  최종   A   B")
    for row in EXAMPLE:
        print(f"{row.family:>4} {row.final:>5} {row.review_a:>3} {row.review_b:>3}")
    try:
        print(analyze_sensitivity(EXAMPLE))
    except NotImplementedError:
        print("실습 14 · 미구현")
