"""실습 83 · 이 파일과 test_influence_custom.py를 작성하세요."""

from influence_inputs import Stability, Trial


def assess(rows: tuple[Trial, ...]) -> Stability:
    """각 원본 사례를 통째로 제외하고 판정 개선이 유지되는지 확인합니다."""
    raise NotImplementedError("README.md의 판정 규칙을 구현하세요.")
