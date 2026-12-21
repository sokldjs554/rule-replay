"""실습 43 · 원문 한 문장만으로 한글 기한과 환불 완료 표현을 해석한다."""

import re

from rule_replay.checks.grounding import Claim

_DIGITS = {char: n for n, char in enumerate("일이삼사오육칠팔구", start=1)}
_REFUND = re.compile(
    r"결제 (?:대금을|금액을) (?:돌려드렸습니다|돌려드렸어요|반환했습니다|반환했어요)[.!。]?"
)
_DURATION = r"(?P<number>[일이삼사오육칠팔구십]{1,3}) ?(?P<unit>일|시간)"
_END = r"(?: \[(?P<citation>[a-zA-Z0-9_/-]{1,96})\])?[.!。]?"
_LIMITS = (
    re.compile(r"반품은 구매 후 " + _DURATION + r"까지 신청할 수 있습니다" + _END),
    re.compile(r"반품 기한은 " + _DURATION + r"입니다" + _END),
)


def parse_korean_number(token: str) -> int | None:
    """표준 한자어 수사 1~99를 정수로 변환하고 지원하지 않는 표기는 None으로 둔다."""
    if not isinstance(token, str):
        raise ValueError("수사는 문자열이어야 합니다.")
    left, ten, right = token.partition("십")
    if not ten:
        return _DIGITS.get(token)
    if left and (left == "일" or left not in _DIGITS):
        return None
    if right and right not in _DIGITS:
        return None
    return 10 * _DIGITS.get(left, 1) + _DIGITS.get(right, 0)


def recover_claim(text: str) -> Claim:
    """허용된 문장 전체가 일치할 때만 환불 완료 또는 반품 기한을 반환한다."""
    if not isinstance(text, str):
        raise ValueError("주장은 문자열이어야 합니다.")
    sentence = re.sub(r"[ \t]+", " ", text.strip(" \t"))
    if _REFUND.fullmatch(sentence):
        return Claim("completed", action="refund")

    for pattern in _LIMITS:
        match = pattern.fullmatch(sentence)
        if match:
            number = parse_korean_number(match["number"])
            if number is not None:
                unit = "calendar_day" if match["unit"] == "일" else "elapsed_hour"
                return Claim("limit", number, unit, match["citation"])
    return Claim("ambiguous")
