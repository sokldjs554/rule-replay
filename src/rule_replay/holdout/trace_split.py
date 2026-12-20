"""Pin the reviewed input split before collecting any labels. No assignment changes."""

import json
from collections import Counter
from pathlib import Path

from rule_replay.holdout import trace_pool, trace_review, traces
from rule_replay.holdout.trace_overlap import Domain, Split
from rule_replay.models import Contract, Key
from rule_replay.policy.document import digest

MANIFEST = "trace-split-v1.json"


class Assignment(Contract):
    id: Key
    domain: Domain
    split: Split
    family: Key
    evidence_hash: str


def _verify_assignments(draft: trace_pool.Draft) -> tuple[Assignment, ...]:
    planned = {
        (k, s): n
        for k, quota in trace_pool.QUOTAS.items()
        for s, n in zip(("calibration", "locked"), quota, strict=True)
    }
    assigned = tuple(
        Assignment(
            id=c.id,
            domain=c.evidence.domain,
            split=c.split,
            family=c.family,
            evidence_hash=digest(c.evidence.model_dump(mode="json")),
        )
        for c in draft.candidates
    )
    if Counter((r.domain, r.split) for r in assigned) != planned:
        raise ValueError("분할별 입력 수가 계획과 다릅니다.")
    if len({r.id for r in assigned}) != len(assigned) or len({r.family for r in assigned}) != len(
        assigned
    ):
        raise ValueError("중복된 입력 또는 가족이 있습니다.")
    return tuple(sorted(assigned, key=lambda a: a.id))


def _review(folder: Path, draft: trace_pool.Draft) -> dict:
    """Require the existing queue and decisions. Never recreate missing evidence."""
    queue = trace_pool.expected_queue(draft)
    if (folder / "overlap-90.json").read_bytes() != trace_pool.queue_bytes(queue):
        raise ValueError("검토 대상 목록이 일치하지 않습니다.")
    data = trace_review.private_round(draft, queue)
    if traces.exact(data.rows):
        raise ValueError("평가 분할 사이에 같은 사례가 있습니다.")
    if not queue.pairs:
        return {"reviewed_pairs": 0, "resolution_hash": None}
    votes = (folder / "trace-votes-a.json", folder / "trace-votes-b.json")
    record = trace_review.assessment(data, votes)
    if (folder / "trace-resolution.json").read_bytes() != trace_review.resolution_bytes(record):
        raise ValueError("기존 검토 기록과 응답이 일치하지 않습니다.")
    if record["blocks"] or any(p["decision"] != "different" for p in record["pairs"]):
        raise ValueError("동일 사례, 보류 또는 모순을 먼저 해결하세요.")
    return {"reviewed_pairs": len(queue.pairs), "resolution_hash": digest(record)}


def checked(folder: Path, *, seal: bool = False) -> tuple[str, trace_pool.Draft]:
    """Rebuild the full manifest on every use. A hash does not authenticate a reviewer."""
    draft = trace_pool.check(folder)
    assigned = _verify_assignments(draft)
    manifest = {
        "protocol": "trace-split-v1",
        "draft_hash": digest(draft.model_dump(mode="json")),
        "references_hash": draft.references_hash,
        "threshold": 90,
        **_review(folder, draft),
        "assignments": [a.model_dump(mode="json") for a in assigned],
        "release_evidence": False,
    }
    path = folder / MANIFEST
    payload = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode()
    if seal:
        try:
            with path.open("xb") as out:
                out.write(payload)
        except FileExistsError:
            pass
    if path.read_bytes() != payload:
        raise ValueError("고정된 분할과 현재 검증 결과가 다릅니다.")
    return digest(manifest), draft
