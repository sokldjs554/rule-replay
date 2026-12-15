"""Deterministic grammar for reviewed Korean return policies.

Never infer a missing applicability condition from a neighbouring clause.
"""

import hashlib
import json
import re

from rule_replay.models import Clause, Document, Policy

_LINE = re.compile(
    r"\[(?P<key>[a-zA-Z0-9_-]{1,40})\]\s*"
    r"(?P<subject>일반 상품|신선식품 품질 문제)(?:은|는)\s*"
    r"(?P<anchor>구매|수령)\s*(?:후|이후)\s*"
    r"(?P<limit>[1-9][0-9]{0,3})\s*(?P<unit>일|시간)\s*(?P<edge>이내|미만)"
    r"(?:에)?\s*반품을 신청할 수 있(?:다|습니다)\.?"
)


def digest(value: object) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def parse(policy: Policy) -> Document:
    clauses = []
    problems = []
    seen = set()
    subjects = set()
    for i, raw in enumerate(policy.text.splitlines(), 1):
        line = " ".join(raw.split())
        if not line:
            continue
        match = _LINE.fullmatch(line)
        if not match:
            problems.append(f"{i}행 · 해석할 수 없는 조항")
            continue
        key = match["key"]
        if key in seen:
            problems.append(f"{i}행 · 조항 ID 중복 ({key})")
            continue
        if match["subject"] in subjects:
            problems.append(f"{i}행 · 적용 대상 중복 ({key})")
        seen.add(key)
        subjects.add(match["subject"])
        clauses.append(
            Clause(
                key=key,
                line=i,
                quote=raw,
                subject="general" if match["subject"] == "일반 상품" else "fresh",
                anchor="purchase" if match["anchor"] == "구매" else "receipt",
                unit="calendar_day" if match["unit"] == "일" else "elapsed_hour",
                limit=int(match["limit"]),
                inclusive=match["edge"] == "이내",
            )
        )
    if not clauses:
        problems.append("인식된 조항 없음")
    return Document(
        policy=policy,
        digest=digest(policy.model_dump(mode="json")),
        clauses=clauses,
        problems=problems,
    )
