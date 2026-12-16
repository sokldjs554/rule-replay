"""Find connected families and equivalent questions across evaluation splits."""

import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Case:
    id: str
    split: Literal["dev", "calibration", "locked"]
    family: str
    text: str


def normalize(value: str) -> str:
    text = " ".join(unicodedata.normalize("NFKC", value).casefold().split())
    if not text:
        raise ValueError("정규화된 질문이 비어 있습니다.")
    return text


def find_leaks(cases: list[Case]) -> list[tuple[str, ...]]:
    """Return every group connected across splits in deterministic order."""
    by_family: dict[str, list[str]] = defaultdict(list)
    by_text: dict[str, list[str]] = defaultdict(list)
    texts: dict[str, str] = {}

    for case in cases:
        if not case.id.strip() or not case.family.strip():
            raise ValueError("사례 ID와 가족 ID는 비워 둘 수 없습니다.")
        if case.id in texts:
            raise ValueError("중복된 사례 ID입니다.")
        if case.split not in ("dev", "calibration", "locked"):
            raise ValueError("지원하지 않는 데이터 분할입니다.")

        text = normalize(case.text)
        texts[case.id] = text
        by_family[case.family].append(case.id)
        by_text[text].append(case.id)

    remaining = {case.id: case for case in cases}
    leaks = []
    for start in cases:
        if start.id not in remaining:
            continue
        stack = [start.id]
        members = []
        splits = set()
        while stack:
            current = remaining.pop(stack.pop(), None)
            if current is None:
                continue
            members.append(current.id)
            splits.add(current.split)
            # 같은 가족이나 문장에 속한 이웃은 최초 방문 때 한 번만 펼친다.
            stack.extend(by_family.pop(current.family, []))
            stack.extend(by_text.pop(texts[current.id], []))

        if len(splits) > 1:
            leaks.append(tuple(sorted(members)))

    return sorted(leaks)
