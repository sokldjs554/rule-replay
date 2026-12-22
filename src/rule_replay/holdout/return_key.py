"""Blind return review. Separate each reviewer's packet from answers and model output."""

import argparse
import json
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Literal
from zipfile import ZIP_DEFLATED, ZipFile

from rule_replay.holdout import return_pool as pool
from rule_replay.holdout.return_screening import verify_round
from rule_replay.models import KST, Contract, Outcome
from rule_replay.policy.document import digest

Version = Literal["v7", "v8"]
Seat = Literal["a", "b"]
PROTOCOL = "return-key-52-v1"
TEMPLATE = Path(__file__).with_name("form") / "return_key.html"


@dataclass(frozen=True)
class Vote:
    order_id: str
    version: Version
    a: Outcome | None
    b: Outcome | None


@dataclass(frozen=True)
class Issue:
    order_id: str
    version: Version
    reason: Literal["deferred", "disagree"]


@dataclass(frozen=True)
class Agreement:
    version: Version
    total: int
    paired: int
    same: int
    kappa: Fraction | None


@dataclass(frozen=True)
class Audit:
    versions: tuple[Agreement, ...]
    issues: tuple[Issue, ...]
    agreed_orders: int


@dataclass(frozen=True)
class Ruling:
    order_id: str
    version: Version
    value: Outcome
    reason: str


@dataclass(frozen=True)
class Answer:
    order_id: str
    v7: Outcome
    v8: Outcome
    adjudicated: tuple[Version, ...]


class Entry(Contract):
    key: str
    v7: Outcome | None
    v8: Outcome | None


class Sheet(Contract):
    protocol: Literal["return-key-52-v1"]
    seat: Seat
    form: str
    kind: Literal["final"]
    answers: tuple[Entry, ...]


@dataclass(frozen=True)
class Batch:
    source: str
    orders: tuple[pool.Order, ...]


def load_round(folder: Path) -> Batch:
    record = verify_round(folder)
    if record["screening"]["status"] != "eligible":
        raise ValueError("분리 검사를 통과한 회차만 검토할 수 있습니다.")
    return Batch(digest(record), pool._load(folder / "candidates.json", pool.CANDIDATES))


def mapping(batch: Batch, seat: Seat) -> dict[str, pool.Order]:
    if seat not in ("a", "b"):
        raise ValueError("검토자 구분을 확인하세요.")
    by_key = {digest([PROTOCOL, batch.source, seat, o.id]): o for o in batch.orders}
    if not by_key or len(by_key) != len(batch.orders):
        raise ValueError("중복되거나 비어 있는 검토 자료입니다.")
    return dict(sorted(by_key.items()))


def packet(batch: Batch, seat: Seat) -> dict:
    rows = [
        {
            "key": key,
            "product": order.product,
            "question": order.question,
            "times": [
                t.astimezone(KST).strftime("%Y-%m-%d %H:%M:%S")
                for t in (order.purchase, order.receipt, order.requested)
            ],
        }
        for key, order in mapping(batch, seat).items()
    ]
    body = {"protocol": PROTOCOL, "seat": seat, "orders": rows}
    return {**body, "form": digest([batch.source, body, TEMPLATE.read_text(encoding="utf8")])}


def render(batch: Batch, seat: Seat) -> str:
    payload = json.dumps(packet(batch, seat), ensure_ascii=False).replace("<", r"\u003c")
    return TEMPLATE.read_text(encoding="utf8").replace("__PACKET__", payload)


def _unique(pairs):
    result = dict(pairs)
    if len(pairs) != len(result):
        raise ValueError("중복 필드")
    return result


def read_sheet(batch: Batch, seat: Seat, path: Path) -> dict[str, Entry]:
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 1_048_576:
            raise ValueError
        raw = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique)
        sheet = Sheet.model_validate(raw)
        if sheet.form != packet(batch, seat)["form"] or sheet.seat != seat:
            raise ValueError
        index = mapping(batch, seat)
        if len(sheet.answers) != len(index) or {a.key for a in sheet.answers} != index.keys():
            raise ValueError
        return {index[a.key].id: a for a in sheet.answers}
    except (OSError, ValueError, RecursionError):
        raise ValueError(
            f"검토자 {seat.upper()}의 회차, 제출 형식과 누락 여부를 확인하세요."
        ) from None


def paired_votes(batch: Batch, a: Path, b: Path) -> tuple[Vote, ...]:
    left, right = read_sheet(batch, "a", a), read_sheet(batch, "b", b)
    return tuple(
        Vote(key, version, getattr(left[key], version), getattr(right[key], version))
        for key in sorted(left)
        for version in ("v7", "v8")
    )


def export(batch: Batch, destination: Path):
    destination.mkdir(mode=0o700, parents=True, exist_ok=False)
    for seat in ("a", "b"):
        name = f"Rule-Replay-52-{seat.upper()}"
        with ZipFile(destination / f"{name}.zip", "x", compression=ZIP_DEFLATED) as z:
            z.writestr(name + ".html", render(batch, seat).encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("round_dir", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    export(load_round(args.round_dir), args.destination)


if __name__ == "__main__":
    main()
