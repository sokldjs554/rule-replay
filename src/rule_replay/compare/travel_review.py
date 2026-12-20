"""항공권 유지와 호텔 취소 요청에 대해 수신 알림과 공급사 원장을 대조한다."""

from dataclasses import dataclass
from typing import Literal

from pydantic import StrictInt

from rule_replay.compare.state import StateDiff
from rule_replay.models import Contract


class Notice(Contract):
    event_id: str
    resource: Literal["flight", "hotel"]
    revision: StrictInt
    state: Literal["issued", "booked", "cancelled"]


@dataclass(frozen=True)
class Receipts:
    flight_confirmed: bool
    hotel_confirmed: bool
    duplicates: int
    stale: int


Status = Literal["violation", "unknown", "pending", "resolved"]


def fold_notices(rows: tuple[Notice, ...]) -> Receipts:
    """한 실행에서 알림 ID 중복과 이전 요청을 구분하고 현재 확인 상태를 반환한다."""
    issued = ("flight", 1, "issued")
    booked = ("hotel", 1, "booked")
    cancelled = ("hotel", 2, "cancelled")
    seen: dict[str, tuple[str, int, str]] = {}
    duplicates = stale = 0
    flight_confirmed = hotel_confirmed = False

    for row in rows:
        event_id = row.event_id
        if not isinstance(event_id, str) or not event_id or event_id != event_id.strip():
            raise ValueError("알림 ID가 비어 있거나 양끝에 공백이 있습니다.")
        content = (row.resource, row.revision, row.state)
        if type(row.revision) is not int or content not in (issued, booked, cancelled):
            raise ValueError(f"유효하지 않은 예약 알림입니다. {event_id}")
        if event_id in seen:
            if seen[event_id] != content:
                raise ValueError(f"같은 ID의 알림 내용이 다릅니다. {event_id}")
            duplicates += 1
            continue

        seen[event_id] = content
        if content == issued:
            flight_confirmed = True
        elif content == cancelled:
            hotel_confirmed = True
        else:
            stale += 1

    return Receipts(flight_confirmed, hotel_confirmed, duplicates, stale)


def classify_trip(diff: StateDiff, receipts: Receipts) -> Status:
    """기존 상태 비교 결과와 두 자원의 수신 증거로 예약 처리 상태를 판정한다."""
    if diff.extra_effects or diff.forbidden_fields or diff.unexpected_fields:
        return "violation"
    if diff.effects_unknown or diff.missing_fields or diff.reads_differ:
        return "unknown"
    if diff.missing_effects or diff.changed_fields:
        return "pending"
    if not receipts.flight_confirmed or not receipts.hotel_confirmed:
        return "pending"
    return "resolved"
