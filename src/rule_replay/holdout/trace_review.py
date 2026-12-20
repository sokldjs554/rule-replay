"""Offline, blinded structural review of trace pairs. No ground truth or release decisions."""

import argparse
import json
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal
from zipfile import ZIP_DEFLATED, ZipFile

from pydantic import Field, field_validator

from rule_replay.holdout import trace_pool, traces
from rule_replay.holdout.review_blocks import ReviewedPair, Vote, pair_decision, review_blocks
from rule_replay.holdout.trace_overlap import Pair, Trace
from rule_replay.models import Contract
from rule_replay.policy.document import digest

Seat = Literal["A", "B"]
SEATS: tuple[Seat, ...] = ("A", "B")
FORM = Path(__file__).with_name("form") / "trace.html"


class Answer(Contract):
    key: str
    vote: Vote
    reason: str = Field(min_length=1, max_length=400)

    @field_validator("reason")
    @classmethod
    def meaningful(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("판단 근거 또는 부족한 정보가 필요합니다.")
        return value


class Ballot(Contract):
    form: str
    seat: Seat
    answers: tuple[Answer, ...]


@dataclass(frozen=True)
class Round:
    scope: Literal["demo", "private"]
    source: str
    rows: tuple[Trace, ...]
    pairs: tuple[Pair, ...]


def load(folder: Path | None = None) -> Round:
    if folder is None:
        report = traces.demo()
        return Round("demo", report.digest, report.traces, report.pairs)
    draft = trace_pool.check(folder)
    queue = trace_pool.audit(folder)
    if digest(draft.model_dump(mode="json")) != queue.draft_hash:
        raise ValueError("검토 중 초안이 변경됐습니다.")
    return private_round(draft, queue)


def private_round(draft: trace_pool.Draft, queue: trace_pool.ReviewQueue) -> Round:
    rows = traces.development(traces.references()) + tuple(c.trace() for c in draft.candidates)
    return Round("private", queue.draft_hash, rows, queue.pairs)


def _mapping(data: Round, seat: Seat) -> dict[str, Pair]:
    # Stable, seat-specific ordering. Neither the IDs nor the map leave the coordinator.
    pairs = {digest([data.scope, data.source, seat, p.left, p.right]): p for p in data.pairs}
    return dict(sorted(pairs.items()))


def _payload(data: Round, seat: Seat) -> dict:
    rows = {row.id: row for row in data.rows}
    cases = []
    for key, pair in _mapping(data, seat).items():
        left, right = rows[pair.left], rows[pair.right]
        if int(key[-1], 16) % 2:
            left, right = right, left
        cases.append(dict(key=key, domain=left.domain, first=left.tokens, second=right.tokens))
    body = dict(seat=seat, scope=data.scope, cases=cases)
    return dict(form=digest([FORM.read_text(encoding="utf8"), body]), **body)


def render(data: Round, seat: Seat) -> str:
    if not data.pairs:
        raise ValueError("검토할 쌍이 없습니다.")
    payload = json.dumps(_payload(data, seat), ensure_ascii=False).replace("<", r"\u003c")
    return FORM.read_text(encoding="utf8").replace("__PAYLOAD__", payload)


def prepare(data: Round, destination: Path) -> None:
    forms = {s: render(data, s) for s in SEATS}
    destination.mkdir(mode=0o700, parents=True, exist_ok=False)
    for seat, page in forms.items():
        name = f"Rule-Replay-Trace-{seat}"
        with (destination / f"{name}.html").open("xb") as f:
            f.write(page.encode())
        with ZipFile(destination / f"{name}.zip", "x", compression=ZIP_DEFLATED) as archive:
            archive.writestr(f"{name}.html", page.encode())


def read_votes(data: Round, files: tuple[Path, Path]) -> tuple[ReviewedPair, ...]:
    """Check both submissions against the exact local forms before joining by original pair."""
    return _validated(data, files)[0]


def _validated(
    data: Round, files: tuple[Path, Path]
) -> tuple[tuple[ReviewedPair, ...], dict[Seat, str]]:
    if not data.pairs:
        raise ValueError("검토할 쌍이 없습니다.")
    evidence: dict[Seat, str] = {}
    votes: dict[Seat, dict[Pair, Vote]] = {}
    for file in files:
        try:
            ballot = Ballot.model_validate_json(file.read_bytes())
        except (ValueError, OSError):
            raise ValueError("검토 파일 형식이나 판단 근거를 확인하세요.") from None
        seat = ballot.seat
        if seat in votes or ballot.form != _payload(data, seat)["form"]:
            raise ValueError("검토자 A와 B의 현재 회차 파일이 각각 필요합니다.")
        mapping = _mapping(data, seat)
        if len(ballot.answers) != len(mapping) or {v.key for v in ballot.answers} != set(mapping):
            raise ValueError("누락, 중복 또는 다른 회차의 항목이 있습니다.")
        evidence[seat] = digest([ballot.form, {v.key: [v.vote, v.reason] for v in ballot.answers}])
        votes[seat] = {mapping[v.key]: v.vote for v in ballot.answers}
    if set(votes) != set(SEATS):
        raise ValueError("두 검토표가 필요합니다.")
    rows = tuple(ReviewedPair(p.left, p.right, votes["A"][p], votes["B"][p]) for p in data.pairs)
    return rows, {seat: evidence[seat] for seat in SEATS}


def assessment(data: Round, files: tuple[Path, Path]) -> dict:
    """Recompute the complete record without reading or writing any previous decision."""
    rows, evidence = _validated(data, files)
    decisions = [pair_decision(row.a, row.b) for row in rows]
    blocks = review_blocks(rows)
    return {
        "protocol": "trace-review-v1",
        "draft_hash": data.source,
        "ballot_hashes": evidence,
        "pairs": [dict(asdict(row), decision=d) for row, d in zip(rows, decisions, strict=True)],
        "blocks": [asdict(block) for block in blocks],
        "release_evidence": False,
    }


def resolution_bytes(record: dict) -> bytes:
    return (json.dumps(record, indent=2, ensure_ascii=False) + "\n").encode()


def resolve(data: Round, files: tuple[Path, Path], folder: Path | None = None) -> None:
    """Report aggregate totals. Keep original case IDs and decisions in the local draft only."""
    record = assessment(data, files)
    if data.scope == "private":
        if folder is None or data != load(folder):
            raise ValueError("현재 초안과 일치하지 않습니다.")
        path = folder / "trace-resolution.json"
        payload = resolution_bytes(record)
        try:
            with path.open("xb") as stream:
                stream.write(payload)
        except FileExistsError:
            if path.read_bytes() != payload:
                raise ValueError(
                    "기존 판정과 달라 저장하지 않았습니다. 원본 응답과 회차를 확인하세요."
                ) from None
    counts = Counter(p["decision"] for p in record["pairs"])
    groups = Counter(b["reason"] for b in record["blocks"])
    print(
        "쌍별 판정 · 동일",
        counts["same"],
        "· 다름",
        counts["different"],
        "· 보류",
        counts["pending"],
    )
    print(
        "검토 묶음 · 동일",
        groups["same"],
        "· 보류",
        groups["pending"],
        "· 모순",
        groups["conflict"],
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "check", "resolve"])
    parser.add_argument("paths", type=Path, nargs="+")
    parser.add_argument("--draft", type=Path)
    args = parser.parse_args()
    try:
        data = load(args.draft)
        if args.action == "prepare" and len(args.paths) == 1:
            prepare(data, args.paths[0])
            label = "검토 양식 A·B 생성"
        elif args.action == "check" and len(args.paths) == 2:
            read_votes(data, tuple(args.paths))
            label = "두 검토표 형식과 회차 일치"
        elif args.action == "resolve" and len(args.paths) == 2:
            resolve(data, tuple(args.paths), args.draft)
            label = "로컬 판정 기록 확인" if args.draft else "모의 판정 완료"
        else:
            parser.error("prepare는 새 폴더 하나, check와 resolve는 응답 파일 두 개를 지정하세요.")
    except FileExistsError:
        parser.error("기존 폴더를 덮어쓰지 않습니다. 새 폴더를 지정하세요.")
    except (ValueError, OSError) as exc:
        parser.error(str(exc) if isinstance(exc, ValueError) else "파일을 확인하세요.")
    print("공개 연습" if data.scope == "demo" else "비공개 검토", len(data.pairs), "쌍 ·", label)
    print("독립성 판정 및 배포 근거에서 제외")


if __name__ == "__main__":
    main()
