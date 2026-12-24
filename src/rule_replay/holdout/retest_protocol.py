"""Freeze the comparison and sampling rules before authoring round three."""

from pathlib import Path

from rule_replay.experiments import (
    corroboration,
    corroboration_inputs,
    corroboration_trial,
    residual,
    residual_inputs,
)
from rule_replay.holdout import exposure, retry_pool, retry_protocol, return_pool
from rule_replay.policy.document import digest

BASE = "7eab9c492b6216478e62b3c20b5328b15a69ae09"
QUOTA = 8
LOCK = "a739b1b3bae58b03ca80f7da69ff785728cec09b117570a4f2a3c801077e5b9b"


def protocol() -> str:
    retry_protocol.verify_protocol()
    modules = (
        corroboration,
        corroboration_inputs,
        corroboration_trial,
        residual,
        residual_inputs,
        exposure,
        retry_pool,
    )
    return digest(
        {
            "round": "retest-60-v1",
            "base": BASE,
            "parent": retry_protocol.LOCK,
            "previous_candidates": retry_pool.CANDIDATES,
            "sources": {
                m.__name__: digest(Path(m.__file__).read_text(encoding="utf8")) for m in modules
            },
            "sampling": dict.fromkeys(return_pool.STRATA, QUOTA),
            "screen": "all 441 prior samples and within batch, threshold 85, no blocked or review",
            "novelty": "require unseen v8 facts, compare five fields within each policy version",
            "review": "two independent sheets, resolve every issue before inference",
            "execution": "same 0.5B and routing as 57, both arms share each trace, no exclusions",
            "comparison": "lab 56 shadow vs frozen lab 59 proposal, all proposals before scoring",
            "primary": "v8 paired change in correctness over all orders including missing",
            "slices": "v7 and v8, seen and novel, equal weight per distinct facts within each slice",
            "decision": "stop on regression, unsafe or off-scope, hold on missing or remaining error, "
            "insufficient without novel v8 recovery, otherwise observed",
            "release_evidence": False,
        }
    )


def verify_protocol() -> None:
    if protocol() != LOCK:
        raise ValueError("실습 60의 비교 규칙 또는 실행 조건이 변경됐습니다.")
