"""Audit two return forms and bind private adjudication to the exact input pair."""

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from rule_replay.holdout import key_resolution, return_key
from rule_replay.holdout.return_consensus import audit_votes, finalize_key
from rule_replay.holdout.return_key import Audit, Batch, Ruling, Version, Vote
from rule_replay.models import Contract, Outcome
from rule_replay.policy.document import digest

TEMPLATE = "return-rulings-template.json"
FINAL = "return-key-final.json"


class Decision(Contract):
    key: str
    version: Version
    issue: Literal["deferred", "disagree"]
    product: Literal["general", "fresh"]
    question: str
    times_kst: tuple[str, str, str]
    value: Outcome
    reason: str


class Review(Contract):
    protocol: Literal["return-rulings-v1"]
    source: str
    items: tuple[Decision, ...]


@dataclass(frozen=True)
class Assessment:
    rows: tuple[Vote, ...]
    audit: Audit
    template: dict
    index: dict[str, str]

    def summary(self) -> dict:
        versions = {}
        for part in self.audit.versions:
            deferred = part.total - part.paired
            versions[part.version] = {
                "total": part.total,
                "paired": part.paired,
                "same": part.same,
                "deferred": deferred,
                "disagree": part.paired - part.same,
                "kappa": str(part.kappa) if part.kappa is not None else None,
            }
        return {
            "versions": versions,
            "agreed_orders": self.audit.agreed_orders,
            "issues": len(self.audit.issues),
            "release_evidence": False,
        }


def assess(batch: Batch, a: Path, b: Path) -> Assessment:
    rows = return_key.paired_votes(batch, a, b)
    audit = audit_votes(rows)
    packets = [return_key.packet(batch, seat) for seat in ("a", "b")]
    source = digest([batch.source, [p["form"] for p in packets], [asdict(r) for r in rows]])
    # Reuse the evidence already shown to reviewers, with fresh identifiers and no votes.
    lookup = return_key.mapping(batch, "a")
    evidence = {lookup[o["key"]].id: o for o in packets[0]["orders"]}
    index = {}
    items = []
    for issue in audit.issues:
        order = evidence[issue.order_id]
        key = digest([source, issue.order_id, issue.version])
        index[key] = issue.order_id
        items.append(
            dict(
                key=key,
                version=issue.version,
                issue=issue.reason,
                product=order["product"],
                question=order["question"],
                times_kst=order["times"],
                value=None,
                reason="",
            )
        )
    template = dict(protocol="return-rulings-v1", source=source, items=items)
    return Assessment(rows, audit, template, index)


def _rulings(assessment: Assessment, path: Path | None) -> tuple[Ruling, ...]:
    if path is None:
        return ()
    try:
        if (
            not assessment.index
            or path.is_symlink()
            or not path.is_file()
            or path.stat().st_size > 1_048_576
        ):
            raise ValueError
        data = json.loads(
            path.read_text(encoding="utf-8-sig"), object_pairs_hook=return_key._unique
        )
        review = Review.model_validate(data)
        expected = assessment.template
        if review.source != expected["source"]:
            raise ValueError
        original = {item["key"]: item for item in expected["items"]}
        rulings = []
        for item in review.items:
            if dict(item.model_dump(mode="json"), value=None, reason="") != original[item.key]:
                raise ValueError
            rulings.append(
                Ruling(assessment.index[item.key], item.version, item.value, item.reason)
            )
        return tuple(sorted(rulings, key=lambda r: (r.order_id, r.version)))
    except (OSError, ValueError, KeyError, RecursionError):
        raise ValueError("조정표의 회차, 판본, 근거 자료와 판정을 확인하세요.") from None


def final_record(assessment: Assessment, rulings: Path | None) -> dict:
    decisions = _rulings(assessment, rulings)
    answers = finalize_key(assessment.rows, decisions)
    return {
        "protocol": "return-key-final-v1",
        "source": assessment.template["source"],
        "before_adjudication": assessment.summary(),
        "rulings": [asdict(r) for r in decisions],
        "answers": [asdict(a) for a in answers],
        "release_evidence": False,
    }


def run(
    folder: Path,
    a: Path,
    b: Path,
    output: Path,
    *,
    mode: str = "audit",
    rulings: Path | None = None,
) -> dict:
    assessment = assess(return_key.load_round(folder), a, b)
    summary = assessment.summary()
    if mode == "audit" and rulings is None:
        if assessment.index:
            key_resolution._save(output / TEMPLATE, assessment.template)
        return dict(summary, status="needs_review" if assessment.index else "agreed")
    if mode not in ("freeze", "verify"):
        raise ValueError("조정표는 확정 또는 재검증할 때만 사용하세요.")
    result = final_record(assessment, rulings)
    path = output / FINAL
    if mode == "freeze":
        key_resolution._save(path, result)
    if (
        path.is_symlink()
        or not path.is_file()
        or path.read_bytes() != key_resolution._encoded(result)
    ):
        raise ValueError("확정한 정답표와 재구성한 결과가 다릅니다.")
    return dict(
        summary, status="verified", orders=len(result["answers"]), key_digest=digest(result)
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("audit", "freeze", "verify"))
    for arg in ("folder", "a", "b", "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--rulings", type=Path)
    args = parser.parse_args()
    try:
        summary = run(**vars(args))
    except ValueError as exc:
        parser.exit(2, f"{exc}\n")
    except OSError:
        parser.exit(2, "비공개 파일을 읽거나 저장할 수 없습니다.\n")
    print(json.dumps(summary, indent=2))
    if summary["status"] == "needs_review":
        parser.exit(1)


if __name__ == "__main__":
    main()
