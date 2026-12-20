"""Audit two final ballots and freeze a complete, local-only answer key."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import NamedTuple

from rule_replay.holdout import trace_key
from rule_replay.holdout.answer_key import audit_labels, build_key
from rule_replay.holdout.trace_key import Batch, Issue, Ruling, Votes
from rule_replay.policy.document import digest

TEMPLATE = "trace-key-review.json"
FINAL = "trace-key-final.json"


def _encoded(data: dict) -> bytes:
    return (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def _save(path: Path, data: dict) -> None:
    """Publish complete bytes without replacing an existing review or answer key."""
    raw = _encoded(data)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with NamedTemporaryFile(dir=path.parent) as file:
        file.write(raw)
        file.flush()
        try:
            path.hardlink_to(file.name)
        except FileExistsError:
            if path.is_symlink() or path.read_bytes() != raw:
                raise ValueError("기존 결과와 다릅니다. 새 폴더를 지정하세요.") from None


def _packet(batch: Batch, rows: tuple[Votes, ...]) -> tuple[dict, dict]:
    forms = [trace_key.payload(batch, seat)["form"] for seat in trace_key.SEATS]
    source = digest([batch.source, forms, [asdict(r) for r in rows]])
    eligible = {(r.case_id, r.field): r.eligible for r in rows}
    index = {}
    items = []
    for issue in audit_labels(rows):
        key = digest([source, issue.case_id, issue.field])
        index[key] = issue
        items.append(
            {
                "evidence": trace_key._case(key, batch.cases[issue.case_id]),
                "field": issue.field,
                "issue": issue.reason,
                "eligible": eligible[issue.case_id, issue.field],
                "value": None,
                "reason": "",
            }
        )
    return {"protocol": "trace-key-review-v1", "source": source, "items": items}, index


def _parse(path: Path, packet: dict, index: dict) -> tuple[Ruling, ...]:
    """Only value and reason can change. Ignore item order and JSON formatting."""
    try:
        data = json.loads(path.read_bytes())
        items = data.pop("items")
        if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
            raise ValueError
        expected = {item["evidence"]["key"]: item for item in packet["items"]}
        rulings = []
        for item in items:
            key = item["evidence"]["key"]
            issue = index[key]
            value = item.pop("value")
            reason = item.pop("reason")
            if digest(dict(item, value=None, reason="")) != digest(expected[key]):
                raise ValueError
            if isinstance(value, list):
                value = tuple(value)
            rulings.append(Ruling(issue.case_id, issue.field, value, reason))
        if data != {k: v for k, v in packet.items() if k != "items"}:
            raise ValueError
        return tuple(sorted(rulings, key=lambda r: (r.case_id, r.field)))
    except (ValueError, KeyError, AttributeError, TypeError, IndexError):
        raise ValueError("조정표 회차나 근거 자료가 다릅니다.") from None


class _Assessment(NamedTuple):
    rows: tuple[Votes, ...]
    packet: dict
    index: dict[str, Issue]
    summary: dict


def _assessment(batch: Batch, files: tuple[Path, Path]) -> _Assessment:
    rows = trace_key.read(batch, files)
    packet, index = _packet(batch, rows)
    summary = dict(
        scope=batch.scope,
        fields=len(rows),
        agreed=len(rows) - len(index),
        deferred=sum(i.reason == "deferred" for i in index.values()),
        disagreed=sum(i.reason == "disagree" for i in index.values()),
        release_evidence=False,
    )
    return _Assessment(rows, packet, index, summary)


def _final(batch: Batch, assessment: _Assessment, rulings: Path | None) -> dict:
    rows, packet, index, summary = assessment
    decisions = _parse(rulings, packet, index) if rulings is not None else ()
    cells = build_key(rows, decisions)
    return {
        "protocol": "trace-key-final-v1",
        **summary,
        "split": batch.source,
        "source": packet["source"],
        "rulings": [asdict(r) for r in decisions],
        "cells": [asdict(c) for c in cells],
    }


def verified(
    batch: Batch, files: tuple[Path, Path], output: Path, rulings: Path | None = None
) -> dict:
    """Reconstruct the final key from the ballots without publishing or repairing anything."""
    result = _final(batch, _assessment(batch, files), rulings)
    if (output / FINAL).read_bytes() != _encoded(result):
        raise ValueError("확정한 정답표와 응답으로 재구성한 결과가 다릅니다.")
    return result


def run(
    files: tuple[Path, Path],
    output: Path,
    *,
    draft: Path | None = None,
    resolve: bool = False,
    rulings: Path | None = None,
) -> dict:
    batch = trace_key.load(draft)
    assessment = _assessment(batch, files)
    _, packet, _, summary = assessment
    if not resolve:
        if rulings is not None:
            raise ValueError("조정표는 확정할 때만 사용합니다.")
        _save(output / TEMPLATE, packet)
    else:
        _save(output / FINAL, _final(batch, assessment, rulings))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("audit", "resolve"))
    parser.add_argument("files", nargs=2, type=Path)
    parser.add_argument("--draft", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rulings", type=Path)
    args = parser.parse_args()
    try:
        summary = run(
            tuple(args.files),
            args.output,
            draft=args.draft,
            resolve=args.action == "resolve",
            rulings=args.rulings,
        )
    except (OSError, ValueError):
        parser.error("분할, 검토표, 조정 대상과 근거 또는 기존 출력 파일을 확인하세요.")
    print(json.dumps(summary))
    print(TEMPLATE if args.action == "audit" else FINAL, "· 배포 승인 근거에서 제외")


if __name__ == "__main__":
    main()
