"""반품 평가 주문의 직접 중복과 유사 질문을 분리한다."""

import re
import unicodedata
from collections import defaultdict
from itertools import chain, combinations, pairwise, product

from rule_replay.holdout.return_pool import THRESHOLD, Link, Reason, Sample, Screening

_ID = re.compile(r"[A-Za-z0-9_-]{1,40}")


def _validated_text(row: Sample) -> str:
    if not isinstance(row, Sample):
        raise ValueError("Sample 객체가 필요합니다.")
    for value in (row.id, row.family):
        if not isinstance(value, str) or not _ID.fullmatch(value):
            raise ValueError("주문 또는 가족 ID 형식이 잘못되었습니다.")
    if row.side not in ("history", "candidate"):
        raise ValueError("주문 구분이 잘못되었습니다.")
    if row.timeline is not None and (
        not isinstance(row.timeline, str) or not re.fullmatch(r"[0-9a-f]{64}", row.timeline)
    ):
        raise ValueError("시간 지문 형식이 잘못되었습니다.")
    if not isinstance(row.question, str) or not 1 <= len(row.question) <= 400:
        raise ValueError("질문은 1~400자 문자열이어야 합니다.")
    folded = unicodedata.normalize("NFKC", row.question).casefold()
    text = "".join(c for c in folded if c.isalnum())
    if len(text) < 2:
        raise ValueError("정규화 후 두 글자 이상이어야 합니다.")
    return text


def compare_orders(left: Sample, right: Sample) -> Link:
    """직접 중복 근거와 서로 다른 글자 쌍의 교집합 크기 및 전체 수를 반환한다."""
    a, b = _validated_text(left), _validated_text(right)
    if left.id == right.id:
        raise ValueError("동일한 주문 ID는 비교할 수 없습니다.")
    reasons: list[Reason] = []
    if left.family == right.family:
        reasons.append("family")
    if left.timeline is not None and left.timeline == right.timeline:
        reasons.append("timeline")
    if a == b:
        reasons.append("text")
    x, y = set(pairwise(a)), set(pairwise(b))
    first, second = sorted((left.id, right.id))
    return Link(first, second, tuple(reasons), len(x & y), len(x) + len(y))


def _groups(graph: dict[str, set[str]]) -> tuple[tuple[str, ...], ...]:
    remaining = set(graph)
    groups = []
    while remaining:
        stack = [remaining.pop()]
        group = []
        while stack:
            node = stack.pop()
            group.append(node)
            neighbors = graph[node] & remaining
            remaining.difference_update(neighbors)
            stack.extend(neighbors)
        groups.append(tuple(sorted(group)))
    return tuple(sorted(groups))


def screen_pool(rows: tuple[Sample, ...], threshold: int = THRESHOLD) -> Screening:
    """직접 중복은 해당 후보만 차단하고 모든 연결을 그룹화한다."""
    if not isinstance(rows, tuple) or type(threshold) is not int or not 1 <= threshold <= 100:
        raise ValueError("주문 튜플과 1~100 사이의 정수 기준값이 필요합니다.")
    seen = set()
    history, candidates = [], []
    for row in rows:
        _validated_text(row)
        if row.id in seen:
            raise ValueError(f"중복 주문 ID {row.id}")
        seen.add(row.id)
        if row.side == "history":
            history.append(row)
        else:
            candidates.append(row)
    if not history or not candidates:
        raise ValueError("과거 주문과 후보가 각각 하나 이상 필요합니다.")

    graph = defaultdict(set)
    direct = set()
    links = []
    for left, right in chain(product(history, candidates), combinations(candidates, 2)):
        link = compare_orders(left, right)
        if link.reasons:
            direct.update((link.left, link.right))
        elif 200 * link.common < threshold * link.total:
            continue
        graph[link.left].add(link.right)
        graph[link.right].add(link.left)
        links.append(link)

    ids = {row.id for row in candidates}
    blocked = ids & direct
    review = (ids & graph.keys()) - blocked
    return Screening(
        blocked=tuple(sorted(blocked)),
        review=tuple(sorted(review)),
        clear=tuple(sorted(ids - graph.keys())),
        groups=_groups(graph),
        links=tuple(sorted(links, key=lambda link: (link.left, link.right))),
        status="blocked" if blocked else "review" if review else "eligible",
    )
