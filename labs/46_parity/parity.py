"""실습 46 · 검증한 빌드와 공개 후보의 일치 여부를 판정한다."""

from collections import Counter

from rule_replay.showcase.inputs import (
    Asset,
    Check,
    Difference,
    Issue,
    Manifest,
    Observation,
    Reason,
)


def compare_assets(
    expected: tuple[Asset, ...], observed: tuple[Asset, ...]
) -> tuple[Difference, ...]:
    """파일명마다 우선순위가 가장 높은 차이 하나를 기록한다."""
    for files in (expected, observed):
        if not isinstance(files, tuple) or not all(isinstance(f, Asset) for f in files):
            raise ValueError("파일 목록은 Asset 튜플이어야 합니다.")

    reference = {f.name: f for f in expected}
    counts = Counter(f.name for f in observed)
    candidate = {f.name: f for f in observed}
    differences = []
    for name in sorted(reference.keys() | candidate.keys()):
        original = reference.get(name)
        current = candidate.get(name)
        issue: Issue
        if counts[name] > 1:
            issue = "duplicate"
        elif original is None:
            issue = "extra"
        elif current is None:
            issue = "missing"
        elif current.size is None and current.sha256 is None:
            issue = "unreadable"
        elif current.size != original.size or current.sha256 != original.sha256:
            issue = "changed"
        else:
            continue
        differences.append(Difference(name, issue))
    return tuple(differences)


def check_build(expected: Manifest, actual: Observation) -> Check:
    """파일, 페이지와 데이터의 커밋, 공개 설정을 독립적으로 확인한다."""
    if not isinstance(expected, Manifest) or not isinstance(actual, Observation):
        raise ValueError("기준은 Manifest, 관측값은 Observation이어야 합니다.")

    differences = compare_assets(expected.files, actual.files)
    reasons: list[Reason] = []
    if differences:
        reasons.append("files")
    if actual.html_commit != expected.commit:
        reasons.append("html_commit")
    if actual.data_commit != expected.commit:
        reasons.append("data_commit")
    if actual.read_only is not True or actual.release_evidence is not False:
        reasons.append("mode")
    return Check(not reasons, tuple(reasons), differences)
