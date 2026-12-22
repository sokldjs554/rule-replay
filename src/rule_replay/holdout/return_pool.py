"""Lab 51. Build a blind screening batch without loading labels or running a predictor."""

import json
from collections import Counter
from dataclasses import dataclass
from datetime import UTC
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, Field, TypeAdapter, model_validator

from rule_replay import store
from rule_replay.adapters import desk
from rule_replay.experiments.policy_capture import plan_digest
from rule_replay.experiments.policy_focus import project
from rule_replay.experiments.safeguard_inputs import POLICIES
from rule_replay.models import Contract, Key, Policy, Scenario
from rule_replay.policy.document import digest

THRESHOLD = 85
STRATA = (
    "general_0_7",
    "general_8_14",
    "general_15_plus",
    "transition",
    "fresh_to_48h",
    "fresh_after_48h",
)
PUBLIC = "44e4b446e9c6c69c6d47dd0496b36be7aafadca761f69d449be33edafe99309e"
PRIOR = "e71d1f5f30113ae8998ce1f194f4646a16a7bed3d08cadce3c4ceb6f58390b95"
CANDIDATES = "2b216d233d2e004134fc393ba8c424ca4d2b0c43f4ae01b0ef609edc2366df1a"
PLAN = "f117a91426ce5435014991b4bfeecc811608c1383ede4529bc2b209c45ca7736"
Side = Literal["history", "candidate"]
Reason = Literal["family", "timeline", "text"]


@dataclass(frozen=True)
class Sample:
    id: str
    side: Side
    family: str
    timeline: str | None
    question: str


@dataclass(frozen=True)
class Link:
    left: str
    right: str
    reasons: tuple[Reason, ...]
    common: int
    total: int


@dataclass(frozen=True)
class Screening:
    blocked: tuple[str, ...]
    review: tuple[str, ...]
    clear: tuple[str, ...]
    groups: tuple[tuple[str, ...], ...]
    links: tuple[Link, ...]
    status: Literal["blocked", "review", "eligible"]


class Order(Contract):
    """Allow only the facts needed to recreate the synthetic return request."""

    id: Key
    family: Key
    product: Literal["general", "fresh"]
    question: str = Field(min_length=2, max_length=400)
    purchase: AwareDatetime
    receipt: AwareDatetime
    requested: AwareDatetime

    @model_validator(mode="after")
    def chronological(self):
        if not self.purchase <= self.receipt <= self.requested:
            raise ValueError("주문, 수령, 신청 시각을 확인하세요.")
        return self

    def scenario(self) -> Scenario:
        return Scenario(**self.model_dump(), title="반품 문의", intent="return", references=[])


def sample(c: Scenario, side: Side) -> Sample:
    instants = [at.astimezone(UTC).isoformat() for at in (c.purchase, c.receipt, c.requested)]
    return Sample(c.id, side, c.family, digest([c.product, *instants]), c.question)


def history() -> tuple[Sample, ...]:
    cases = [*json.loads(store.data_file("cases")), *json.loads(store.data_file("review_cases"))]
    questions = desk.cases()
    if digest([*cases, *questions]) != PUBLIC:
        raise ValueError("공개 대조 자료가 변경됐습니다.")
    return tuple(sample(Scenario.model_validate(row), "history") for row in cases) + tuple(
        Sample(r["id"], "history", r["id"], None, r["question"]) for r in questions
    )


def practice() -> tuple[Sample, ...]:
    """Public controls only. These synthetic examples are excluded from the private round."""
    known = history()
    base = next(s for s in known if s.id == "R10")
    examples = (
        Sample("LAB1", "candidate", base.family, None, "다시 확인할 주문을 찾아주세요"),
        Sample(
            "LAB2", "candidate", "demo2", base.timeline, "예전에 결제한 상품의 접수를 확인합니다"
        ),
        Sample("LAB3", "candidate", "demo3", None, base.question + "!"),
        Sample("LAB4", "candidate", "demo4", None, "ABCDEFGHIJK"),
        Sample("LAB5", "candidate", "demo5", None, "ABCDEFGHIJZ"),
        Sample("LAB6", "candidate", "demo6", None, "광학 장비 보관함을 돌려보내려고 합니다"),
    )
    return known + examples


def _load(path: Path, fingerprint: str) -> tuple[Order, ...]:
    # Compare the complete input before validation. Never include private values in errors.
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024 * 1024:
            raise ValueError
        data = json.loads(path.read_text(encoding="utf8"))
        if digest(data) != fingerprint:
            raise ValueError
        return TypeAdapter(tuple[Order, ...]).validate_python(data)
    except (ValueError, OSError, RecursionError):
        raise ValueError("비공개 입력 파일 또는 지문을 확인하세요.") from None


def coverage(orders: tuple[Order, ...]) -> dict[str, int]:
    """Inventory predeclared time ranges without producing any expected outcomes."""
    policies = [Policy.model_validate_json(store.data_file(v)) for v in ("v7", "v8")]
    if any(
        digest(p.model_dump(mode="json")) != POLICIES[v]
        for v, p in zip(("v7", "v8"), policies, strict=True)
    ):
        raise ValueError("고정 정책이 변경됐습니다.")
    counts = Counter(stratum(order, *policies) for order in orders)
    return {group: counts[group] for group in STRATA}


def stratum(order: Order, before: Policy, after: Policy) -> str:
    """Classify the time window once per order, for both policy versions."""
    old, new = (project(order.scenario(), p).facts for p in (before, after))
    if new.applicability == "uncertain":
        return "transition"
    if order.product == "fresh":
        return "fresh_to_48h" if new.elapsed <= 172800 else "fresh_after_48h"
    if old.elapsed <= 7:
        return "general_0_7"
    return "general_8_14" if new.elapsed <= 14 else "general_15_plus"


def private_batch(folder: Path) -> tuple[Sample, ...]:
    """Private inputs must match round one. The development CLI never loads them."""
    prior = _load(folder / "prior.json", PRIOR)
    candidates = _load(folder / "candidates.json", CANDIDATES)
    if (
        len(prior) != 280
        or coverage(candidates) != dict.fromkeys(STRATA, 8)
        or plan_digest(focused=True) != PLAN
    ):
        raise ValueError("회차 구성이나 모델 조건이 다릅니다.")
    rows = (
        history()
        + tuple(sample(o.scenario(), "history") for o in prior)
        + tuple(sample(o.scenario(), "candidate") for o in candidates)
    )
    if len({r.id for r in rows}) != len(rows):
        raise ValueError("회차 사례 ID가 중복됐습니다.")
    return rows


def commitment() -> str:
    return digest(
        {
            "protocol": "return-split-51-v1",
            "public": PUBLIC,
            "prior": PRIOR,
            "candidates": CANDIDATES,
            "threshold": THRESHOLD,
            "strata": dict.fromkeys(STRATA, 8),
            "model_plan": PLAN,
            "policies": POLICIES,
            "reference_commit": "6c6672b0c6b1ab290813b90560ab9fb0e6095d32",
            "release_evidence": False,
        }
    )
