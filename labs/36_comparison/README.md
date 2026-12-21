# 실습 36 · 같은 사례에서 두 판정기 비교하기

[실습 35](../35_scoring/)에서 한 판정기의 답을 채점했다. 이번에는 기존 방식과 후보 방식에 같은 사례와 정답을 적용한다. 두 방식의 통과 건수가 같더라도 한 건이 개선되고 다른 한 건이 회귀했을 수 있다. 미응답으로 인해 위험 오판이 사라진 것처럼 보이는 문제도 검사한다.

## 시작

저장소 루트에서 실행한다. 데모는 공개 가상 입력 5건, 7개 항목을 쓴다. 모델 다운로드, API 키, 검토자 파일은 필요 없다.

```bash
git switch main
git pull --ff-only origin main
git switch -c practice/comparison-36
uv sync --frozen
uv run --frozen pytest -q labs/36_comparison/test_comparison_setup.py
uv run --frozen python labs/36_comparison/comparison_demo.py
```

[comparison.py](comparison.py)와 [test_comparison_custom.py](test_comparison_custom.py)에 필요한 import와 본문만 작성한다. [공통 반환 자료형](../../src/rule_replay/experiments/trace_comparison.py)과 제공한 테스트는 수정하지 않는다.

## 1. pair_cases(baseline, candidate)

입력 두 개는 각각 `tuple[Trial, ...]`이다. [Trial](../../src/rule_replay/holdout/trace_scoring.py)의 필드 순서는 `case_id, field, expected, actual, eligible=()`이다. 실습 35의 [compare_fields](../../src/rule_replay/holdout/scoring.py)를 재사용한다. 두 함수 모두 아래 조건을 위반하면 `ValueError`를 발생시킨다.

- 각 입력은 실습 35의 구조 및 값 검사를 통과해야 한다. 빈 입력, 중복과 필드 누락은 허용하지 않는다.
- 두 입력의 `(case_id, field)` 집합이 일치해야 한다. 같은 키에서 정답 `expected`와 선택 가능한 사건 번호 `eligible`도 일치해야 한다. 예측 `actual`만 다를 수 있다.
- 순서는 자유다. 입력을 수정하지 않는다. 미응답은 해당 행을 유지하고 `actual=None`으로 표현한다. `"unknown"`과 `()`은 실제 예측이다.

각 사례 ID마다 `CasePair(case_id, baseline, candidate)` 하나를 만들고, ID의 파이썬 문자열 오름차순으로 정렬한 튜플을 반환한다. 두 방식의 결과는 각각 `Outcome(passed, unsafe, unavailable)`이다.

| 속성 | True인 조건 |
| --- | --- |
| passed | 해당 사례의 모든 항목이 match |
| unsafe | 해당 사례에 unsafe인 항목이 하나 이상 |
| unavailable | 해당 사례에 unavailable인 항목이 하나 이상 |

위반을 놓치고 삭제 결과에는 응답하지 않았다면 `Outcome(False, True, True)`다. 한 항목의 미응답으로 다른 항목의 위험 정보를 지우지 않는다.

## 2. compare_runs(baseline, candidate)

1번의 사례별 결과를 사용한다. [실습 13](../../src/rule_replay/experiments/paired.py)의 `Pair`와 `compare_pairs`를 활용한다. 반환값은 `Comparison(paired, baseline_unavailable, candidate_unavailable, new_unsafe, cleared_unsafe, risk_unassessed)`다.

- `paired`는 `PairedResult`다. 각 사례 ID를 한 가족으로 삼고 두 방식의 완전 일치 여부를 비교한다. 미응답도 실패(False)로 분모에 남긴다. 모든 사례를 포함하므로 `incomplete`는 0이다. `delta`는 후보 통과율에서 기존 통과율을 뺀 값이다. 양측 정확 McNemar 검정값은 실습 13의 결과를 그대로 쓴다.
- `baseline_unavailable`과 `candidate_unavailable`은 각 방식에서 미응답이 하나 이상인 사례 수다. 양쪽 모두 미응답이면 각각 한 건이다.
- `risk_unassessed`는 어느 한쪽이라도 미응답이 있는 사례 수다. 양쪽 모두 미응답이어도 한 건이다. 해당 사례는 위험 변화 집계에서만 제외한다.
- 양쪽 모두 완전히 관찰된 사례에서만 `new_unsafe`(기존 False → 후보 True)와 `cleared_unsafe`(기존 True → 후보 False)를 센다. 한 사례의 위험 항목 수가 바뀌더라도 양쪽 모두 위험이면 변화는 0건이다. 위험 해소가 곧 완전 일치를 뜻하지는 않는다.

## 입력과 기대 결과

```python
from rule_replay.holdout.trace_scoring import Trial
from rule_replay.experiments.paired import PairedResult
from rule_replay.experiments.trace_comparison import CasePair, Comparison, Outcome

before = (
    Trial("A", "trip", "pending", "resolved"),
    Trial("B", "trip", "unknown", "unknown"),
)
after = (
    Trial("B", "trip", "unknown", None),
    Trial("A", "trip", "pending", "pending"),
)
assert pair_cases(before, after) == (
    CasePair("A", Outcome(False, True, False), Outcome(True, False, False)),
    CasePair("B", Outcome(True, False, False), Outcome(False, False, True)),
)
assert compare_runs(before, after) == Comparison(
    PairedResult(0, 1, 1, 0, 0, 0.0, 1.0), 0, 1, 0, 1, 1
)
```

A는 개선, B는 회귀다. 두 방식 모두 1/2건을 통과했다. A의 위험은 해소됐고 B의 위험 변화는 판단할 수 없다.

## 3. 직접 작성할 테스트

제공한 사례와 다른 ID와 사건 번호를 쓴다. [테스트 파일](test_comparison_custom.py)의 두 함수를 완성한다.

1. 한 동의 사례에서 기존 방식은 위반 사건을 누락하고 삭제 결과는 맞힌다. 후보는 위반 번호를 모두 맞히고 삭제에는 미응답한다. 두 함수의 반환값을 직접 계산한 기대값과 비교한다. 위험 해소는 0건, 위험 변화 미판정은 1건이다.
2. 두 방식의 행 수, ID, 정답과 예측을 동일하게 두고 한쪽의 `eligible`에 선택하지 않은 번호 하나를 추가한다. 양쪽은 개별적으로 유효해야 한다. 두 함수가 각각 `ValueError`를 발생시키는지 검사한다.

## 검증

```bash
uv run --frozen ruff format labs/36_comparison
uv run --frozen ruff check labs/36_comparison
uv run --frozen pytest -q labs/36_comparison
uv run --frozen python labs/36_comparison/comparison_demo.py --compare
```

초기에는 환경 검사 3개만 통과하고 미구현 100개가 실패한다. 목표는 환경 3개, 계약 98개, 직접 작성한 테스트 2개를 합친 **103개 통과**다. 데모의 가상 입력에서는 양쪽 통과 1건, 개선 2건, 회귀 1건, 양쪽 실패 1건이다. 통과율 차이는 +0.2, 위험 신설과 해소는 각각 1건, 위험 변화 미판정은 2건이다.

[실제 비교 준비](../../docs/holdout.md#실습-36-비교-조건-고정)는 별도 운영 절차다. 이 실습의 가상 출력으로 모델 성능을 보고하지 않는다.
