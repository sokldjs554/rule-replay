"""실습 16 · 기존 예약과 확정 청구를 반영해 다음 실험의 예산을 판단한다."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Event:
    job: str
    kind: Literal["reserve", "settle"]
    amount: int  # microUSD


@dataclass(frozen=True)
class Budget:
    spent: int
    reserved: int
    available: int
    shortfall: int
    allowed: bool


def check_budget(limit: int, events: tuple[Event, ...], requested: int) -> Budget:
    """다음 실험 하나를 추가할 수 있는지 확인한다. 금액 단위와 계약은 README 참고."""

    def validate_amount(amount: int) -> None:
        if type(amount) is not int or amount < 0:
            raise ValueError("금액은 0 이상의 정수여야 합니다.")

    validate_amount(limit)
    validate_amount(requested)

    # 정산 후에도 최초 예약액을 보존해 늦게 온 재전송을 검증한다.
    reservations: dict[str, int] = {}
    settlements: dict[str, int] = {}
    for event in events:
        if not isinstance(event.job, str) or not event.job.strip():
            raise ValueError("작업 ID는 비어 있지 않은 문자열이어야 합니다.")
        job = event.job.strip()
        validate_amount(event.amount)

        if event.kind == "reserve":
            history = reservations
        elif event.kind == "settle":
            if job not in reservations:
                raise ValueError(f"예약이 없는 작업입니다. {job}")
            history = settlements
        else:
            raise ValueError("지원하지 않는 작업 기록입니다.")

        if job in history and history[job] != event.amount:
            raise ValueError(f"{job}의 {event.kind} 금액이 기존 기록과 다릅니다.")
        history[job] = event.amount

    spent = sum(settlements.values())
    reserved = sum(amount for job, amount in reservations.items() if job not in settlements)
    available = limit - spent - reserved
    return Budget(
        spent=spent,
        reserved=reserved,
        available=available,
        shortfall=max(0, requested - available),
        allowed=requested <= available,
    )
