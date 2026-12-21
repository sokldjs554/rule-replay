"""실습 46 · 검증한 빌드와 공개 후보의 일치 여부를 판정한다."""

from rule_replay.showcase.inputs import Asset, Check, Difference, Manifest, Observation


def compare_assets(
    expected: tuple[Asset, ...], observed: tuple[Asset, ...]
) -> tuple[Difference, ...]:
    """파일 이름별로 차이를 하나씩 판정해 정렬한 결과를 반환하세요."""
    raise NotImplementedError("실습 46 · 파일 대조")


def check_build(expected: Manifest, actual: Observation) -> Check:
    """파일, 두 커밋과 읽기 전용 설정의 모든 불일치를 함께 보고하세요."""
    raise NotImplementedError("실습 46 · 공개 후보 판정")
