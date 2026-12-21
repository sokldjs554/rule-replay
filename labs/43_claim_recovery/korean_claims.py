"""실습 43 · 원문 한 문장만으로 한글 기한과 환불 완료 표현을 해석한다."""

from rule_replay.checks.grounding import Claim


def parse_korean_number(token: str) -> int | None:
    """표준 한자어 수사 1~99를 정수로 변환하고 지원하지 않는 표기는 None으로 둔다."""
    raise NotImplementedError("실습 43 · 한글 수사 해석")


def recover_claim(text: str) -> Claim:
    """지원하는 확정 표현만 Claim으로 변환하고 그 밖의 문장은 ambiguous로 남긴다."""
    raise NotImplementedError("실습 43 · 환불 완료 및 기한 해석")
