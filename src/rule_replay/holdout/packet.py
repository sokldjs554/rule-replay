"""Create private, unlabeled purchase-date packets for independent review."""

import json
import random
import secrets
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import Field, TypeAdapter
from sqlalchemy import Connection

from rule_replay import store
from rule_replay.adapters import desk
from rule_replay.models import KST, Contract, Scenario
from rule_replay.policy.document import digest
from rule_replay.policy.semantic import MODEL, REVISION
from rule_replay.registry import splits
from rule_replay.registry.storage import Hash, put

ITEMS = """텀블러 우산 수첩 가습기 마우스 조명 커튼 액자 운동화 모자
보조배터리 스피커 독서대 손목시계 물병 주전자 목도리 필통 의자 슬리퍼
책꽂이 거울 머그컵 충전기 키보드 스탠드 쿠션 탁상시계 공책 펜
스카프 담요 지갑 화분 손전등 바구니 주방저울 빨래건조대 발판 이어폰""".split()
PHRASES = [
    "{date}에 결제한 {item}, 아직 포장 그대로인데 반품 접수 부탁드립니다.",
    "오늘 {item} 반품을 신청합니다. 주문한 날은 {date}입니다.",
    "{item} 주문일이 {date}인데 지금 반품할 수 있으면 접수해 주세요.",
    "미개봉 {item} 반품 요청입니다. {date} 구매 건이에요.",
    "{date} 주문 내역 중 {item} 한 건을 반품하고 싶어요.",
    "결제일 {date}, 품목 {item}. 기한 안이면 반품 접수해 주세요.",
    "{item} 구매를 취소하고 싶습니다. {date} 결제 건으로 반품 처리 부탁해요.",
    "받은 날짜와 구매일이 달라요. {date}에 산 {item} 반품을 신청합니다.",
]


class Item(Contract):
    split: Literal["calibration", "locked"]
    case: Scenario


class Match(Contract):
    case_id: str
    other: str
    cosine: float = Field(ge=-1, le=1, allow_inf_nan=False)


class TransitionPlan(Contract):
    protocol: Literal["transition-pairs-v1"] = "transition-pairs-v1"
    previous_sources: list[Hash] = Field(min_length=1)
    # Only the selected synthetic reference orders. No ballots or split labels.
    neighbors: list[Scenario]
    predictor: Hash

    def registration_key(self) -> str:
        return digest([self.protocol, self.previous_sources])


class Packet(Contract):
    inputs: list[Item]
    policies: list[dict]
    matches: list[Match]
    check_id: Hash
    model: str = MODEL
    revision: str = REVISION
    # Legacy packet digests must remain byte-for-byte reproducible.
    plan: TransitionPlan | None = Field(default=None, exclude_if=lambda value: value is None)


def generate(seed: int) -> list[Item]:
    rng = random.Random(seed)
    items = rng.sample(ITEMS, len(ITEMS))
    result = []
    for i, name in enumerate(items):
        group = "calibration" if i < 15 else "locked"
        day = (0, 6, 7, 8, 10, 13, 14, 15, 20, 7, 14, 8, 12, 15, 5)[i % 15]
        # Include pre-effective orders, midnight boundaries and late deliveries.
        purchase = datetime(
            2026,
            11 if i in (3, 12, 19, 31, 33) else 12,
            rng.randint(26, 29) if i in (3, 12, 19, 31, 33) else rng.randint(1, 23),
            rng.choice([0, 10, 19, 23]),
            rng.randint(0, 59),
            tzinfo=KST,
        )
        requested = purchase + timedelta(days=day)
        if day:
            requested = requested.replace(hour=rng.choice([0, 12, 23]), minute=rng.choice([0, 59]))
        else:
            requested += timedelta(minutes=5)
        receipt = min(purchase + timedelta(hours=rng.randint(1, 85)), requested)
        key = "H" + digest([seed, i])[:15]
        text = PHRASES[i % 3 if group == "calibration" else 3 + i % 5].format(
            date=purchase.strftime("%m월 %d일"), item=name
        )
        case = Scenario(
            id=key,
            family=key,
            intent="return",
            product="general",
            references=["standard"],
            title=name,
            question=text,
            purchase=purchase,
            receipt=receipt,
            requested=requested,
        )
        result.append(Item(split=group, case=case))
    rng.shuffle(result)
    return result


def reference_cases(conn):
    return store.load_cases(conn) + TypeAdapter(list[Scenario]).validate_json(
        store.data_file("review_cases")
    )


def references(conn):
    return {c.id: c.question for c in reference_cases(conn)} | {
        c["id"]: c["question"] for c in desk.cases()
    }


def batch(items):
    return splits.Batch(
        cases=[
            splits.Candidate(
                id=x.case.id, family=x.case.family, split=x.split, text=x.case.question
            )
            for x in items
        ]
    )


def build(conn: Connection, items, matcher, *, prior: tuple[Scenario, ...] = ()) -> Packet:
    report, _ = splits.inspect(conn, batch(items))
    if not report["clear"]:
        raise ValueError("Cross-split overlap. Rebuild before review.")
    ws = store.workspace(conn)
    known = references(conn)
    known.update({case.id: case.question for case in prior})
    matches = matcher(items, known)
    groups = {**dict.fromkeys(known, "dev"), **{x.case.id: x.split for x in items}}
    if (
        len(matches) != len(items)
        or {m.case_id for m in matches} != {x.case.id for x in items}
        or any(m.other not in groups or groups[m.other] == groups[m.case_id] for m in matches)
    ):
        raise ValueError("Missing semantic screening")
    packet = Packet(
        inputs=items,
        policies=[d.model_dump(mode="json") for d in (ws.comparison.before, ws.comparison.after)],
        matches=matches,
        check_id=report["check_id"],
    )
    return packet


def register(conn, packet):
    body = {"packet": digest(packet.model_dump(mode="json"))}
    if packet.plan:
        # Keep one blind sample per protocol and frozen history, even for concurrent exports.
        put(
            conn,
            "transition-round",
            body,
            request_key=packet.plan.registration_key(),
        )
    return put(conn, "holdout-draft", body)


def write(path: Path, value):
    with path.open("x", encoding="utf8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.write("\n")


def export(conn, path: Path, matcher):
    return write_packet(conn, path, build(conn, generate(secrets.randbits(128)), matcher))


def write_packet(conn, path: Path, packet: Packet):
    key = register(conn, packet)
    path.mkdir(mode=0o700, parents=True, exist_ok=False)
    data = packet.model_dump(mode="json")
    write(path / "packet.json", data)
    texts = references(conn) | {x.case.id: x.case.question for x in packet.inputs}
    if packet.plan:
        texts.update({c.id: c.question for c in packet.plan.neighbors})
    write(
        path / "neighbors.json",
        [{**m.model_dump(), "other_text": texts[m.other]} for m in packet.matches],
    )
    for slot in ("a", "b", "arbiter"):
        write(
            path / f"{slot}.json",
            {
                "draft": key,
                "seat": slot,
                "reviewer": None,
                "votes": {x.case.id: None for x in packet.inputs} if slot != "arbiter" else {},
            },
        )
    return {
        "draft": key,
        "candidates": len(packet.inputs),
        "neighbors": len(packet.matches),
        "status": "unreviewed",
    }
