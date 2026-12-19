"""실습 22 · 검색 보류 기준별 정확도와 판정 가능 비율."""

from collections import Counter
from dataclasses import dataclass


@dataclass(frozen=True)
class Sample:
    case_id: str
    repeat: int
    margin: int
    correct: bool


@dataclass(frozen=True)
class Point:
    cutoff: int
    answered: int
    correct: int
    wrong: int
    abstained: int
    coverage: float
    accuracy: float | None
    failure_rate: float


def build_curve(rows: tuple[Sample, ...]) -> tuple[Point, ...]:
    """한 모델의 보류 기준별 집계. 경계와 분모는 README를 따른다."""
    if not rows:
        return ()

    seen: set[tuple[str, int]] = set()
    counts: Counter[int] = Counter()
    hits: Counter[int] = Counter()
    for row in rows:
        if not isinstance(row.case_id, str) or not row.case_id.strip():
            raise ValueError("사례 ID는 비어 있지 않은 문자열이어야 합니다.")
        if type(row.repeat) is not int or not 0 <= row.repeat <= 4:
            raise ValueError("회차는 0부터 4까지의 정수여야 합니다.")
        if type(row.margin) is not int or not 0 <= row.margin <= 2_000_000:
            raise ValueError("점수 차이는 0부터 2,000,000까지의 정수여야 합니다.")
        if type(row.correct) is not bool:
            raise ValueError("정답 여부는 bool이어야 합니다.")
        key = (row.case_id.strip(), row.repeat)
        if key in seen:
            raise ValueError(f"중복된 사례와 회차입니다. {key}")
        seen.add(key)
        counts[row.margin] += 1
        if row.correct:
            hits[row.margin] += 1

    total = len(rows)

    def point(cutoff: int, answered: int, correct: int) -> Point:
        wrong = answered - correct
        abstained = total - answered
        return Point(
            cutoff=cutoff,
            answered=answered,
            correct=correct,
            wrong=wrong,
            abstained=abstained,
            coverage=answered / total,
            accuracy=correct / answered if answered else None,
            failure_rate=(wrong + abstained) / total,
        )

    answered = total
    correct = sum(hits.values())
    points = [point(0, answered, correct)]
    # 기준과 같은 점수는 판정하므로 다음 정수에서 동점 그룹을 함께 보류한다.
    for margin in sorted(counts):
        answered -= counts[margin]
        correct -= hits[margin]
        points.append(point(margin + 1, answered, correct))
    return tuple(points)
