"""실습 18 · 판정별 혼동행렬과 macro F1."""

from dataclasses import dataclass
from typing import get_args

from rule_replay.verdict.classify import Kind

LABELS: tuple[Kind, ...] = get_args(Kind)


@dataclass(frozen=True)
class Sample:
    id: str
    expected: Kind
    predicted: Kind


@dataclass(frozen=True)
class Metrics:
    matrix: tuple[tuple[int, ...], ...]
    f1: tuple[float | None, ...]
    macro_f1: float | None
    intended: int
    false_blocks: int
    false_block_rate: float | None


def score_verdicts(rows: tuple[Sample, ...]) -> Metrics:
    """한 판정 방식의 결과를 집계한다. 행과 열의 순서 및 분모는 README 참고."""
    index = {label: i for i, label in enumerate(LABELS)}
    counts = [[0] * len(LABELS) for _ in LABELS]
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row.id, str) or not row.id.strip():
            raise ValueError("실험 ID는 비어 있지 않은 문자열이어야 합니다.")
        sample_id = row.id.strip()
        if sample_id in seen:
            raise ValueError(f"중복된 실험 ID입니다. {sample_id}")
        seen.add(sample_id)
        if row.expected not in LABELS or row.predicted not in LABELS:
            raise ValueError(f"등록되지 않은 판정입니다. {sample_id}")
        counts[index[row.expected]][index[row.predicted]] += 1

    scores = []
    for i, row_counts in enumerate(counts):
        # 행 합과 열 합을 더하면 2TP + FN + FP가 된다.
        denominator = sum(row_counts) + sum(row[i] for row in counts)
        scores.append(2 * row_counts[i] / denominator if denominator else None)
    defined = [score for score in scores if score is not None]

    changes = counts[index["intended_change"]]
    intended = sum(changes)
    blocking = ("missed_change", "regression", "persistent", "forbidden_write")
    false_blocks = sum(changes[index[label]] for label in blocking)

    return Metrics(
        matrix=tuple(tuple(row) for row in counts),
        f1=tuple(scores),
        macro_f1=sum(defined) / len(defined) if defined else None,
        intended=intended,
        false_blocks=false_blocks,
        false_block_rate=false_blocks / intended if intended else None,
    )
