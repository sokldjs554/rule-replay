"""Blind outcome annotation, separate from split review, model predictions and release gates."""

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from zipfile import ZIP_DEFLATED, ZipFile

from pydantic import StrictInt

from rule_replay.holdout import trace_split, traces
from rule_replay.holdout.trace_review import SEATS, Seat
from rule_replay.models import Contract
from rule_replay.policy.document import digest

FieldName = Literal["trip", "uses", "erasure"]
Value = str | tuple[int, ...] | None
TEMPLATE = Path(__file__).with_name("form") / "key.html"
ACTIONS = ("read", "reuse", "schedule", "dispatch")


@dataclass(frozen=True)
class Votes:
    case_id: str
    field: FieldName
    a: Value
    b: Value
    eligible: tuple[int, ...] = ()


@dataclass(frozen=True)
class Issue:
    case_id: str
    field: FieldName
    reason: Literal["disagree", "deferred"]


@dataclass(frozen=True)
class Ruling:
    case_id: str
    field: FieldName
    value: Value
    reason: str


@dataclass(frozen=True)
class Cell:
    case_id: str
    field: FieldName
    value: Value
    source: Literal["agreement", "ruling"]


class TravelLabel(Contract):
    key: str
    trip: Literal["resolved", "pending", "unknown", "violation"] | None


class ConsentLabel(Contract):
    key: str
    uses: tuple[StrictInt, ...] | None
    erasure: Literal["verified", "unknown", "violation"] | None


class Sheet(Contract):
    protocol: Literal["trace-key-v1"]
    form: str
    seat: Seat
    answers: tuple[TravelLabel | ConsentLabel, ...]


@dataclass(frozen=True)
class Batch:
    scope: Literal["demo", "private"]
    source: str
    cases: dict[str, traces.Evidence]


def load(folder: Path | None = None) -> Batch:
    if folder is not None:
        source, draft = trace_split.checked(folder)
        return Batch("private", source, {c.id: c.evidence for c in draft.candidates})
    public = traces.references()
    cases = {k: public[k] for k in ("T-retry", "T-unavailable", "C-late_read", "C-pending")}
    return Batch("demo", digest([e.model_dump(mode="json") for e in cases.values()]), cases)


def _mapping(batch: Batch, seat: Seat) -> dict[str, str]:
    return dict(
        sorted((digest(["key-v1", batch.scope, batch.source, seat, k]), k) for k in batch.cases)
    )


def _case(key: str, item: traces.Evidence) -> dict:
    if isinstance(item, traces.Booking):
        return {"key": key, "domain": "travel", "tokens": traces.tokens(item)}
    return {
        "key": key,
        "domain": "consent",
        "events": [e.model_dump() for e in item.events],
        "proof": item.proof.model_dump(),
    }


def payload(batch: Batch, seat: Seat) -> dict:
    cases = [_case(key, batch.cases[k]) for key, k in _mapping(batch, seat).items()]
    # Keep like tasks together without exposing the split or original case order.
    cases.sort(key=lambda c: c["domain"] != "travel")
    body = dict(protocol="trace-key-v1", scope=batch.scope, seat=seat, cases=cases)
    return dict(form=digest([TEMPLATE.read_text(encoding="utf8"), body]), **body)


def prepare(batch: Batch, destination: Path) -> None:
    template = TEMPLATE.read_text(encoding="utf8")
    destination.mkdir(mode=0o700, parents=True, exist_ok=False)
    for seat in SEATS:
        data = json.dumps(payload(batch, seat), ensure_ascii=False).replace("<", r"\u003c")
        page = template.replace("__PACKET__", data).encode()
        name = f"Rule-Replay-Key-{seat}"
        with (destination / f"{name}.html").open("xb") as f:
            f.write(page)
        with ZipFile(destination / f"{name}.zip", "x", compression=ZIP_DEFLATED) as archive:
            archive.writestr(name + ".html", page)


def _eligible(item: traces.Memory) -> tuple[int, ...]:
    return tuple(e.seq for e in item.events if e.kind in ACTIONS)


def read(batch: Batch, files: tuple[Path, Path]) -> tuple[Votes, ...]:
    """Check provenance and structure only. Even an explicit abstention is a submitted field."""
    submitted = {}
    for path in files:
        try:
            sheet = Sheet.model_validate_json(path.read_bytes())
        except (OSError, ValueError):
            raise ValueError("최종 응답 파일 형식을 확인하세요.") from None
        seat = sheet.seat
        if seat in submitted or sheet.form != payload(batch, seat)["form"]:
            raise ValueError("같은 회차의 A와 B가 각각 필요합니다.")
        mapping = _mapping(batch, seat)
        if len(sheet.answers) != len(mapping) or {r.key for r in sheet.answers} != set(mapping):
            raise ValueError("중복, 누락 또는 다른 회차의 항목이 있습니다.")
        results = {}
        for answer in sheet.answers:
            case_id = mapping[answer.key]
            item = batch.cases[case_id]
            if isinstance(item, traces.Memory) and isinstance(answer, ConsentLabel):
                uses = answer.uses
                if uses is not None and (
                    len(uses) != len(set(uses)) or not set(uses) <= set(_eligible(item))
                ):
                    raise ValueError("선택할 수 없는 사건 번호이거나 번호가 중복됐습니다.")
                results[case_id] = {
                    "uses": None if uses is None else tuple(sorted(uses)),
                    "erasure": answer.erasure,
                }
            elif isinstance(item, traces.Booking) and isinstance(answer, TravelLabel):
                results[case_id] = {"trip": answer.trip}
            else:
                raise ValueError("해당 업무의 응답 필드가 아닙니다.")
        submitted[seat] = results
    if set(submitted) != set(SEATS):
        raise ValueError("두 검토표가 필요합니다.")
    return tuple(
        Votes(
            k,
            field,
            submitted["A"][k][field],
            submitted["B"][k][field],
            _eligible(batch.cases[k]) if field == "uses" else (),
        )
        for k in sorted(batch.cases)
        for field in sorted(submitted["A"][k])
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("seal", "verify", "prepare", "check"):
        step = sub.add_parser(action)
        step.add_argument("--draft", type=Path, required=action in ("seal", "verify"))
        if action == "prepare":
            step.add_argument("destination", type=Path)
        if action == "check":
            step.add_argument("files", nargs=2, type=Path)
    args = parser.parse_args()
    try:
        if args.action in ("seal", "verify"):
            _, draft = trace_split.checked(args.draft, seal=args.action == "seal")
            print("분할 고정 확인", len(draft.candidates), "건")
            for split in ("calibration", "locked"):
                print(split, sum(c.split == split for c in draft.candidates))
        else:
            batch = load(args.draft)
            if args.action == "prepare":
                prepare(batch, args.destination)
                print(batch.scope, "· A와 B 양식 생성 · 각", len(batch.cases), "건")
            else:
                rows = read(batch, tuple(args.files))
                print(batch.scope, "· 회차와 형식 일치 ·", len(rows), "항목 · 합의 판정 전")
    except FileExistsError:
        parser.error("기존 양식 폴더를 보존합니다. 새 폴더를 지정하세요.")
    except (OSError, ValueError):
        parser.error("입력과 검토 기록, 고정된 분할 또는 응답 파일을 확인하세요.")
    print("정답 확정 및 배포 승인 근거에서 제외")


if __name__ == "__main__":
    main()
