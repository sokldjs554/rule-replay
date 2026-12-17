"""Prepare a blind paired experiment without reading labels or running either predictor."""

import random
import secrets
from datetime import date, datetime, time, timedelta
from pathlib import Path

from sqlalchemy import Connection

from rule_replay import db, store
from rule_replay.holdout import packet
from rule_replay.models import KST, Scenario
from rule_replay.policy.document import digest
from rule_replay.registry import splits
from rule_replay.registry.leakage import normalize
from rule_replay.registry.storage import checked

# Different product names and language from the original purchase-date packets.
PRODUCTS = """줄자 독서등 화분받침 자전거벨 조리도구함 드립포트 운동가방 다리미판 접이식카트 서류꽂이
냄비받침 액세서리함 수납바구니 세탁망 옷걸이 바지걸이 도어스토퍼 소파덮개 자석보드 공구함
강판 머리띠 빗자루 손거울 케이블함 라벨기 명함첩 발매트 키보드받침 파일철
밀폐용기 건조대커버 컵받침 방석 전기포트 캠핑매트 침낭 모래시계 실내화 다용도집게""".split()
TEMPLATES = {
    "calibration": (
        "{when} 주문 내역 중 {item} 한 개를 반품하고 싶습니다.",
        "{item} 반품 건입니다. 구매한 날은 {when}입니다. 접수해 주세요.",
        "구매일 {when}, 상품명 {item}. 오늘 반품을 신청할 수 있을까요?",
    ),
    "locked": (
        "반품 접수를 부탁드려요. {when}에 주문한 {item} 건입니다.",
        "{when} 구입 내역에서 {item} 한 개만 반품할게요.",
        "{item} 구매 기록에 {when}이라고 나와요. 오늘 반품 신청 부탁해요.",
        "이제 반품하려고 합니다. {item} 주문일은 {when}이에요.",
        "제가 {when}에 산 상품은 {item}입니다. 지금 반품 접수가 가능한가요?",
    ),
}


def predictor_digest() -> str:
    root = Path(__file__).resolve().parents[1]
    files = (
        "models.py",
        "policy/document.py",
        "policy/transition.py",
        "experiments/transition.py",
        "compare/sandbox.py",
        "experiments/paired.py",
        "experiments/transition_audit.py",
        "holdout/paired_review.py",
        "holdout/freeze.py",
        "holdout/followup.py",
        "compare/replay.py",
        "compare/state.py",
        "release/evidence.py",
        "verdict/evaluate.py",
        "verdict/classify.py",
        "checks/answer.py",
        "checks/grounding.py",
        "checks/outcomes.py",
        "checks/resolution.py",
        "reviews/metrics.py",
        "reviews/agreement.py",
    )
    return digest({name: (root / name).read_text(encoding="utf8") for name in files})


def dates(case: Scenario):
    return case.purchase.astimezone(KST).date(), case.requested.astimezone(KST).date()


def generate(seed: int, effective: date, excluded: list[Scenario]) -> list[packet.Item]:
    """Stratify by elapsed days and order timing only. No outcome-based sampling."""
    rng = random.Random(seed)
    products = rng.sample(PRODUCTS, 40)
    used = {dates(case) for case in excluded}
    # Do not reissue the four dates offered by the public interactive demonstration.
    demo = effective - timedelta(days=1)
    used.update((demo, demo + timedelta(days=n)) for n in (7, 8, 14, 15))
    # Already visible in the public transition exercise and API tests.
    used.update(
        (effective + timedelta(days=start), effective + timedelta(days=end))
        for start, end in ((-4, 6), (-3, 7), (0, 8))
    )
    result = []
    for split, counts in (("calibration", (4, 4, 4, 3)), ("locked", (7, 6, 7, 5))):
        bands = ((5, 7), (8, 14), (15, 21), (1, 21))
        for index, ((low, high), count) in enumerate(zip(bands, counts, strict=True)):
            choices = []
            for age in range(low, high + 1):
                offsets = range(-age, 0) if index < 3 else range(0, 25)
                for offset in offsets:
                    start = effective + timedelta(days=offset)
                    pair = (start, start + timedelta(days=age))
                    if pair not in used:
                        choices.append(pair)
            if len(choices) < count:
                raise ValueError("Not enough unused date combinations")
            for start, end in rng.sample(choices, count):
                used.add((start, end))
                item = products.pop()
                template = rng.choice(TEMPLATES[split])
                key = "P" + digest([seed, len(result)])[:20]
                purchase = datetime.combine(
                    start, time(rng.choice([0, 11, 23]), rng.randrange(60)), KST
                )
                requested = datetime.combine(
                    end, time(rng.choice([0, 13, 23]), rng.randrange(60)), KST
                )
                case = Scenario(
                    id=key,
                    family=key,
                    intent="return",
                    product="general",
                    references=["standard"],
                    title=item,
                    question=template.format(when=start.strftime("%m월 %d일"), item=item),
                    purchase=purchase,
                    receipt=min(purchase + timedelta(hours=rng.randint(1, 60)), requested),
                    requested=requested,
                )
                result.append(packet.Item(split=split, case=case))
    rng.shuffle(result)
    return result


def history(conn: Connection, directories: list[Path]):
    expected = {
        checked(row)["source"]
        for row in conn.execute(store.selected(db.registry_objects, kind="holdout"))
    }
    prior = {}
    for directory in directories:
        data = packet.Packet.model_validate_json((directory / "packet.json").read_bytes())
        source = digest(data.model_dump(mode="json"))
        if source in prior:
            raise ValueError("Duplicate historical packet")
        prior[source] = data
    if not expected or expected != prior.keys():
        raise ValueError("Supply the original packets for every frozen round in this database")
    return prior


def prepare(conn: Connection, directories: list[Path], matcher) -> packet.Packet:
    prior = history(conn, directories)
    past = tuple(row.case for p in prior.values() for row in p.inputs)
    known = packet.reference_cases(conn)
    effective = store.read_document(conn, "v8").policy.effective_from
    items = generate(secrets.randbits(128), effective, [*past, *known])
    # The usual leakage check compares splits. Also reject reuse within the same split.
    dev = splits.development(conn)
    seen_ids = {c.id for c in dev} | {c.id for c in past}
    families = {c.family for c in dev} | {c.family for c in past}
    texts = {c.text for c in dev} | {digest(normalize(c.question)) for c in past}
    used_dates = {dates(c) for c in (*past, *known)}
    for row in items:
        case = row.case
        if dates(case) in used_dates:
            raise ValueError("Reused purchase and request dates")
        used_dates.add(dates(case))
        text = digest(normalize(case.question))
        if case.id in seen_ids or case.family in families or text in texts:
            raise ValueError("Reused question, ID or order family")
        seen_ids.add(case.id)
        families.add(case.family)
        texts.add(text)
    data = packet.build(conn, items, matcher, prior=past)
    matched = {m.other for m in data.matches}
    plan = packet.TransitionPlan(
        previous_sources=sorted(prior),
        neighbors=[case for case in past if case.id in matched],
        predictor=predictor_digest(),
    )
    return data.model_copy(update={"plan": plan})
