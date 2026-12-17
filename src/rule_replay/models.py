"""Public contracts. Cases have no dependency on answers or agent output."""

from datetime import date
from typing import Annotated, Literal, Self
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from rule_replay.policy.retrieval import Match
from rule_replay.policy.selection import Selection
from rule_replay.policy.window import Change

Key = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,40}$")]
Outcome = Literal["승인", "거절", "검토"]
KST = ZoneInfo("Asia/Seoul")


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


Transition = Literal["unspecified", "existing_orders", "new_orders_only"]


class Policy(Contract):
    version: Key
    effective_from: date
    # The transition is based on order date even if a clause uses delivery for its window.
    transition: Transition
    text: str = Field(min_length=1, max_length=16000)


class Clause(Contract):
    key: Key
    line: int
    quote: str
    subject: Literal["general", "fresh"]
    anchor: Literal["purchase", "receipt"]
    unit: Literal["calendar_day", "elapsed_hour"]
    limit: int = Field(ge=1, le=9999)
    inclusive: bool


class Document(Contract):
    policy: Policy
    digest: str
    clauses: list[Clause]
    problems: list[str]


class Delta(Contract):
    key: Key
    before: Clause | None
    after: Clause | None
    kind: Literal[
        "changed", "added", "removed", "wording", "unchanged", "unresolved", "equivalent"
    ]
    fields: list[str]
    window_change: Change | None


class Scenario(Contract):
    id: Key
    family: Key
    title: str
    intent: Literal["return", "delivery"]
    product: Literal["general", "fresh"]
    question: str
    references: list[Key]
    purchase: AwareDatetime
    receipt: AwareDatetime
    requested: AwareDatetime

    @model_validator(mode="after")
    def chronological(self) -> Self:
        if not self.purchase <= self.receipt <= self.requested:
            raise ValueError("주문·수령·신청 시각의 순서를 확인하세요.")
        return self


class Expectation(Contract):
    case_id: Key
    old: Outcome
    new: Outcome
    basis: str
    required: list[str]


class Oracle(Contract):
    revision: Key
    status: Literal["draft", "verified"]
    before_digest: str
    after_digest: str
    dataset_digest: str
    labels: list[Expectation]


class Impact(Contract):
    case_id: Key
    group: Literal["linked", "guard", "review", "outside"]
    reasons: list[str]


class Retrieval(Contract):
    matches: tuple[Match, ...]
    semantic_status: Literal["ready", "unavailable", "not_applicable"]
    top_k: int


class Comparison(Contract):
    before: Document
    after: Document
    changes: list[Delta]
    metadata_changes: list[str]
    review_reasons: list[str]
    impacts: list[Impact]
    retrieval: Retrieval
    selection: Selection
    selection_note: str | None


class AnalyzeRequest(Contract):
    before: Policy
    after: Policy

    @model_validator(mode="after")
    def distinct(self) -> Self:
        if self.before.version == self.after.version and self.before != self.after:
            raise ValueError("서로 다른 내용은 다른 버전 ID를 사용하세요.")
        return self


class Workspace(Contract):
    agent: str
    dataset: str
    cases: list[Scenario]
    oracle: Oracle
    comparison: Comparison
