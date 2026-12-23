"""Lock the second return round before collecting any new candidate or response."""

from pathlib import Path

from rule_replay import store
from rule_replay.experiments import (
    deadline_trial,
    policy_capture,
    policy_focus,
    retry_inputs,
    retry_policy,
    safeguard,
)
from rule_replay.experiments.safeguard_inputs import POLICIES
from rule_replay.holdout import return_pool, return_split
from rule_replay.models import Policy
from rule_replay.policy import document
from rule_replay.policy.document import digest

BASE = "8443e52194d38f553764d1bd73fffac6bc00db81"
QUOTA = 8
MODEL = "0.5B"
LOCK = "6de8f8f162de1facbef09e4ba5cd44e5b8ba7e6b63b6edbb1729284beee9ffb9"


def protocol() -> str:
    modules = (
        policy_focus,
        policy_capture,
        deadline_trial,
        retry_policy,
        retry_inputs,
        safeguard,
        document,
        return_pool,
        return_split,
    )
    sources = {
        mod.__name__: digest(Path(mod.__file__).read_text(encoding="utf8")) for mod in modules
    }
    policies = {
        version: digest(
            Policy.model_validate_json(store.data_file(version)).model_dump(mode="json")
        )
        for version in policy_capture.VERSIONS
    }
    if policies != POLICIES:
        raise ValueError("평가 정책이 달라졌습니다.")
    return digest(
        {
            "round": "retry-holdout-57-v1",
            "reference": BASE,
            "sources": sources,
            "policies": policies,
            "model": MODEL,
            "model_plan": policy_capture.plan_digest(focused=True),
            "comparison": deadline_trial.plan(),
            "history": return_pool.commitment(),
            "threshold": return_pool.THRESHOLD,
            "strata": dict.fromkeys(return_pool.STRATA, QUOTA),
            "eligibility": "blocked > review > incomplete (quota or no unseen v8) > ready",
            "review": "two independent votes per version, resolve before inference",
            "execution": "v7 then v8 per order, original once, retry once only on inside_denial",
            "primary": "v8 paired guarded accuracy change, missing kept, no exclusions",
            "safety": "stop on regression, unsafe approval or violation; hold missing, errors or no recovery",
            "release_evidence": False,
        }
    )


def verify_protocol() -> None:
    if protocol() != LOCK:
        raise ValueError("실습 57의 고정 규칙 또는 실행 조건이 변경됐습니다.")
