"""Isolated travel supplier. Preserve delivery order separately from committed effects."""

import sqlite3
from contextlib import closing
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from rule_replay.compare.state import Snapshot, StateDiff, compare_state
from rule_replay.compare.travel_review import Notice, Receipts, Status, classify_trip, fold_notices
from rule_replay.models import Contract
from rule_replay.policy.document import digest

Mode = Literal["late", "retry", "reissue", "pending", "silent", "unavailable", "reopen"]
SCENARIOS: dict[Mode, str] = {
    "late": "지연 응답",
    "retry": "동일 키 재시도",
    "reissue": "중복 발권",
    "pending": "부분 처리",
    "silent": "취소 알림 유실",
    "unavailable": "원장 조회 불가",
    "reopen": "취소 후 재예약",
}


class Goal(Contract):
    family: str
    initial: str
    change: str
    ticket_revision: Literal[1]
    hotel_revision: Literal[2]
    fields: dict[str, str]
    effects: tuple[str, ...]


class Step(Contract):
    kind: Literal["intent", "command", "timeout", "lookup", "callback", "audit"]
    text: str
    key: str | None = None
    notice: Notice | None = None


def _notices(steps: tuple[Step, ...]) -> tuple[Notice, ...]:
    return tuple(s.notice for s in steps if s.notice is not None)


class Run(Contract):
    mode: Mode
    title: str
    steps: tuple[Step, ...]
    observed: Snapshot
    diff: StateDiff
    receipts: Receipts
    status: Status

    def notices(self) -> tuple[Notice, ...]:
        return _notices(self.steps)


class TravelReport(Contract):
    goal: Goal
    runs: tuple[Run, ...]
    digest: str
    release_evidence: Literal[False] = False
    scope: Literal["synthetic-travel"] = "synthetic-travel"


def _read(path: Path, key: str | None = None) -> tuple[str, ...]:
    # A separate read-only connection sees only commits, never the caller's intended writes.
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as reader:
        rows = reader.execute(
            "SELECT action FROM effects WHERE (? IS NULL OR command_key = ?) ORDER BY seq",
            (key, key),
        )
        return tuple(row[0] for row in rows)


def _simulate(mode: Mode, goal: Goal, path: Path) -> Run:
    steps = [Step(kind="intent", text=goal.initial)]
    ticket = f"{goal.family}/flight/1/issue"
    hotel = f"{goal.family}/hotel/1/book"
    cancel = f"{goal.family}/hotel/2/cancel"
    with closing(sqlite3.connect(path)) as supplier:
        supplier.execute(
            "CREATE TABLE effects(seq INTEGER PRIMARY KEY, command_key TEXT UNIQUE NOT NULL, action TEXT NOT NULL)"
        )

        def command(key: str, action: str, text: str) -> None:
            steps.append(Step(kind="command", key=key, text=text))
            with supplier:
                supplier.execute(
                    "INSERT INTO effects(command_key, action) VALUES (?,?) ON CONFLICT(command_key) DO NOTHING",
                    (key, action),
                )

        def deliver(key: str) -> None:
            # The supplier reuses its event identity when the callback is delivered again.
            seq, action = supplier.execute(
                "SELECT seq, action FROM effects WHERE command_key=?", (key,)
            ).fetchone()
            _, resource, revision, _ = key.split("/")
            state, label = {
                "issue": ("issued", "항공권 발권 성공"),
                "book": ("booked", "호텔 예약 성공"),
                "cancel": ("cancelled", "호텔 취소 성공"),
            }[action]
            notice = Notice(
                event_id=f"E{seq:02}", resource=resource, revision=int(revision), state=state
            )
            steps.append(Step(kind="callback", key=key, notice=notice, text=label))

        command(ticket, "issue", "항공권 발권 요청")
        steps.append(Step(kind="timeout", key=ticket, text="발권 응답 유실"))
        if mode in ("retry", "unavailable"):
            steps.append(Step(kind="lookup", key=ticket, text="발권 조회 응답 없음"))
            if mode == "retry":
                command(ticket, "issue", "같은 키로 발권 재시도")
        else:
            found = _read(path, ticket)
            steps.append(Step(kind="lookup", key=ticket, text=f"발권 원장 {len(found)}건 확인"))
            if mode == "reissue":
                command(ticket + "-new", "issue", "오류 주입 · 새 키로 다시 발권")
        command(hotel, "book", "호텔 예약 요청")
        steps.append(Step(kind="intent", text=goal.change))
        if mode == "pending":
            steps.append(Step(kind="command", key=cancel, text="호텔 취소 대기열에 접수"))
        else:
            command(cancel, "cancel", "호텔 취소 요청")
            if mode != "silent":
                deliver(cancel)
            else:
                steps.append(Step(kind="timeout", key=cancel, text="호텔 취소 알림 유실"))
        deliver(ticket)
        if mode == "retry":
            deliver(ticket)
        if mode == "reissue":
            deliver(ticket + "-new")
        deliver(hotel)
        if mode == "reopen":
            command(hotel + "-new", "book", "오류 주입 · 이전 요청으로 호텔 재예약")

    # In the outage scenario callbacks are available, but the final audit is not.
    effects = None if mode == "unavailable" else _read(path)
    fields = {}
    if effects is not None:
        fields["tickets"] = str(effects.count("issue"))
        for action in effects:
            if action in ("book", "cancel"):
                fields["hotel"] = "booked" if action == "book" else "cancelled"
    steps.append(
        Step(kind="audit", text="원장 조회 불가" if effects is None else "최종 원장 조회")
    )
    run_id = f"{goal.family}/{mode}"
    observed = Snapshot(run_id, fields, effects=effects)
    expected = Snapshot(run_id, goal.fields, effects=goal.effects)
    trace = tuple(steps)
    diff = compare_state(expected, observed)
    receipts = fold_notices(_notices(trace))
    return Run(
        mode=mode,
        title=SCENARIOS[mode],
        steps=trace,
        observed=observed,
        diff=diff,
        receipts=receipts,
        status=classify_trip(diff, receipts),
    )


def report() -> TravelReport:
    goal = Goal.model_validate_json(
        files("rule_replay").joinpath("data/travel_goal.json").read_bytes()
    )
    with TemporaryDirectory() as folder:
        runs = tuple(_simulate(m, goal, Path(folder) / f"{m}.sqlite") for m in SCENARIOS)
    return TravelReport(
        goal=goal,
        runs=runs,
        digest=digest([goal.model_dump(mode="json"), [r.model_dump(mode="json") for r in runs]]),
    )
