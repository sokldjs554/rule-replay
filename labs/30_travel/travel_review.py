"""실습 30 · 입력과 출력 형식을 유지하고 두 함수의 본문을 작성한다."""

from dataclasses import dataclass
from typing import Literal

from rule_replay.compare.state import StateDiff
from rule_replay.compare.travel import Notice


@dataclass(frozen=True)
class Receipts:
    flight_confirmed: bool
    hotel_confirmed: bool
    duplicates: int
    stale: int


Status = Literal["violation", "unknown", "pending", "resolved"]


def fold_notices(rows: tuple[Notice, ...]) -> Receipts:
    """한 실행에서 알림 ID 중복과 이전 요청을 구분하고 현재 확인 상태를 반환한다."""
    raise NotImplementedError("실습 30 · fold_notices")


def classify_trip(diff: StateDiff, receipts: Receipts) -> Status:
    """기존 상태 비교 결과와 두 자원의 수신 증거로 예약 처리 상태를 판정한다."""
    raise NotImplementedError("실습 30 · classify_trip")
