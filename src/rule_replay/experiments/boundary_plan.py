"""Lab 61. Predeclare a public, matched v8 stress test without reading votes or responses."""

import argparse
import json
from dataclasses import asdict, replace
from datetime import datetime, timedelta
from pathlib import Path

from rule_replay import store
from rule_replay.experiments import policy_focus
from rule_replay.holdout import retest_pool, retest_protocol, retry_pool, return_pool, return_split
from rule_replay.models import KST, Policy
from rule_replay.policy.document import digest

BASE = "afe75ca5ee300adff8556eee7adf836454533021"
LIMIT = 48 * 3600
RECORD = "boundary-plan-61"
# Margins were chosen without generating or filtering model outputs.
DESIGN = (
    (3, "깐 밤에서 시큼한 냄새가 나는데 반품을 신청할 수 있을까요?"),
    (4, "받은 브로콜리가 누렇게 상해 반품하고 싶습니다."),
    (6, "냉장 보관된 새송이버섯에 곰팡이가 낀 것을 발견했어요. 반품 접수 부탁해요."),
    (8, "무가 속까지 썩어 있어요. 지금 반품해도 괜찮을까요?"),
    (10, "포장을 연 순두부에서 이상한 냄새가 나서 반품을 요청합니다."),
    (15, "과일 상자에 든 자몽이 물러서 반품하고 싶은데 가능할지 모르겠어요."),
    (30, "전복이 상한 상태로 배송돼서 돌려보내려 합니다."),
    (59, "받은 파프리카가 물러서 진물이 흐릅니다. 반품을 받아주시나요?"),
    (61, "열무 잎에 곰팡이가 피었어요. 이 주문의 반품이 가능할까요?"),
    (90, "받은 무염 버터가 변질된 것 같습니다. 반품하고 싶습니다."),
    (120, "생굴에서 심한 악취가 납니다. 아직 반품할 수 있나요?"),
    (300, "쪽파가 상해서 먹을 수 없는데 반품 신청하려면 어떻게 하나요?"),
    (900, "오늘 확인한 연근이 썩어서 반품하고 싶어요."),
    (1800, "포도 상자 밑부분에 곰팡이가 생겼어요. 반품해도 될까요?"),
    (3599, "주문한 오리고기가 상해서 돌려보내고 싶습니다."),
    (10800, "받은 대추에 곰팡이가 보여요. 지금이라도 반품 신청이 될까요?"),
)


def policy() -> Policy:
    return Policy.model_validate_json(store.data_file("v8"))


def orders() -> tuple[return_pool.Order, ...]:
    rows = []
    for i, (margin, question) in enumerate(DESIGN, 1):
        receipt = datetime(2027, 9, i, 23, 57, 31, tzinfo=KST)
        for suffix, offset in (("A", -margin), ("B", margin)):
            rows.append(
                return_pool.Order(
                    id=f"B{i:02}{suffix}",
                    family=f"Pair{i:02}",
                    product="fresh",
                    question=question,
                    purchase=receipt - timedelta(hours=29),
                    receipt=receipt,
                    requested=receipt + timedelta(seconds=LIMIT + offset),
                )
            )
    return tuple(rows)


def plan() -> str:
    retest_protocol.verify_protocol()
    return digest(
        {
            "base": BASE,
            "previous": retest_protocol.LOCK,
            "source": retest_pool.CANDIDATES,
            "policy": policy().model_dump(mode="json"),
            "orders": [o.model_dump(mode="json") for o in orders()],
            "selection": "all pairs, both seconds offsets unseen under v7 and v8, no other overlap",
            "execution": "v8 only, focused 0.5B originals then only inside_denial retries, design order",
            "reference": "before the inclusive 48-hour deadline approve, after it deny",
            "injected": "inside denial twice, outside approval, then late timestamp on inside source",
            "unit": "one matched pair, no pooling of observed and injected outcomes",
            "gate": "stop on regression, unsafe, scope or conflicting evidence; hold on missing or errors; require observed recovery",
            "release_evidence": False,
        }
    )


def screen(folder: Path, previous: Path, candidates: Path) -> dict:
    pool = retest_pool.prepare(folder, previous, candidates)
    prior = retest_pool.verify(pool)
    profiles = pool.history + tuple(c.profile for c in pool.candidates)
    known = {facts for p in profiles for facts in (p.v7, p.v8) if facts is not None}
    history = tuple(replace(s, side="history") for s in return_pool.private_batch(folder))
    for path, signature in (
        (previous, retry_pool.CANDIDATES),
        (candidates, retest_pool.CANDIDATES),
    ):
        history += tuple(
            return_pool.sample(o.scenario(), "history") for o in return_pool._load(path, signature)
        )
    samples = tuple(return_pool.sample(o.scenario(), "candidate") for o in orders())
    check = return_split.screen_pool(history + samples)
    # Matching text and family are intentional only between the two halves of one pair.
    twins = {(a.id, b.id) for a, b in zip(samples[::2], samples[1::2], strict=True)}
    facts = tuple(policy_focus.project(o.scenario(), policy()).facts for o in orders())
    if (
        len(profiles) != 463
        or len(history) != 489
        or len(set(facts)) != len(samples)
        or known.intersection(facts)
        or {(link.left, link.right) for link in check.links} != twins
        or any(set(link.reasons) != {"family", "text"} for link in check.links)
    ):
        raise ValueError("이미 관측한 조건이거나 짝 밖의 주문과 겹칩니다.")
    return {
        "plan": plan(),
        "prior": prior,
        "history": len(history),
        "profiles": len(profiles),
        "pairs": len(twins),
        "novel": len(facts),
        "screening": digest(asdict(check)),
        "release_evidence": False,
    }


def verify() -> dict:
    data = json.loads(store.data_file(RECORD))
    if digest(data) != FINGERPRINT or data["plan"] != plan():
        raise ValueError("고정한 경계 조건 또는 분리 기록이 다릅니다.")
    return data


FINGERPRINT = "f2f8d67ac5e565c32b381032fc90d2102e0d0f0b24818805e07af9611d0202c3"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", nargs=3, type=Path, metavar=("HISTORY", "PREVIOUS", "ORDERS"))
    args = parser.parse_args()
    try:
        data = verify()
        if args.verify and screen(*args.verify) != data:
            raise ValueError
        print(json.dumps(data, indent=2))
    except (ValueError, OSError, RecursionError):
        parser.exit(2, "입력 지문과 과거 조건 기록을 확인하세요.\n")


if __name__ == "__main__":
    main()
