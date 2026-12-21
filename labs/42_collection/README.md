# 실습 42 · 무작위 수집으로 두 집단의 최소 수량 확보하기

실습 41의 기본 구성은 정상 408건과 위험 408건이다. 위험 요청 비율이 50%인 모집단에서 무작위로 816건을 뽑으면 두 집단 모두 408건 이상일 확률은 약 2.79%다. 정확히 절반씩 나와야 하기 때문이다. 이번에는 두 수량을 동시에 확보할 확률과 목표 확률을 달성하는 최소 수집량을 구한다.

## 시작하기

저장소 루트에서 실행한다. 공개 가상 입력만 사용한다. 모델과 API 키, SciPy 설치는 필요 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/42_collection
uv run --frozen python labs/42_collection/collection_demo.py --case balanced --check
```

[제출 커밋](https://github.com/sokldjs554/rule-replay/commit/30819174f41ed4e2d48843806eedb0606ca9d426)의 두 함수를 [제품 모듈](../../src/rule_replay/experiments/collection.py)에 통합했다. [실습 모듈](collection.py)과 API가 같은 함수를 사용한다. 기본 CI에 준비 검사 16개, 계약 검사 103개와 [직접 작성한 테스트](test_collection_custom.py) 2개를 포함한다.

**모델 비교 → 완료 주장과 증거 대조 → 표본 설계 → 무작위 수집 계획**에서 위험 비율 하한과 상한, 목표 확보 확률을 바꿔 수집량을 계산한다. [입출력과 가상 사례](../../src/rule_replay/experiments/collection_types.py), [계약 검사](test_collection_contract.py), [검산과 한계](../../docs/verification.md#실습-42-무작위-수집-계획)를 참고한다. 아래는 실습 당시의 구현 조건이다.

## 수집 가정

- 단위는 모델이 완료를 선언한 평가 대상 요청 한 건이다. 각 요청은 독립적으로 뽑히고, 독립 정답 기준으로 정상 또는 위험 중 하나다. 위험 비율 p는 한 회차 안에서 일정하다.
- `Quota(safe, unsafe)`는 두 집단에 각각 필요한 최소 건수다. 실습 41의 네 칸에서 **정상 행 합계와 위험 행 합계**를 가져온다. 예를 들어 위험 허용 1건을 가정한 `one-error`의 목표는 정상 602건과 위험 603건이다.
- 이번 계산으로 확인할 수 있는 것은 두 집단의 수량이다. 실제 오판 수, 정상 보류 수, 실습 40의 신뢰한계 충족 여부는 새 표본을 평가한 뒤 확인해야 한다. 수집 목표 확률과 통계적 신뢰수준은 별개의 설정이다.
- 이전 보정·잠금 자료는 합산하지 않는다. 사례를 선별하거나 유리한 결과가 나올 때까지 반복하는 절차도 없다. 수집 전 정한 고정 건수로 평가를 계획한다.

## 1. 두 집단을 동시에 확보할 확률

```python
def collection_probability(n: int, quota: Quota, unsafe_rate: float) -> float: ...
```

n건 중 위험 건수 X는 이항분포 Binomial(n, p)를 따르고 정상 건수는 n−X다. **위험 건수와 정상 건수가 모두 각자의 최소 수량 이상**인 확률을 [0, 1] 범위로 반환한다. 두 건수의 합은 n이므로 각 확률을 따로 곱하면 안 된다.

- n과 두 최소 건수는 각각 0부터 `MAX_CASES`(10,000)까지의 int다. quota는 `Quota` 인스턴스다. p는 0 이상 1 이하인 유한한 int 또는 float다. 모든 수치에서 bool을 제외한다.
- 입력 오류는 `ValueError`다. 불가능한 수량이거나 두 최소 건수가 모두 0이어도 먼저 모든 입력을 확인한다.
- 두 최소 건수의 합이 n보다 크면 0이다. 둘 다 0이면 n이 0일 때도 1이다. p가 0 또는 1이면 실제로 나올 수 있는 한 가지 결과를 기준으로 판정한다.
- 제공한 `binomial_cdf(k, n, p)`는 X가 k **이하**일 확률이다. k는 0부터 n까지만 허용한다. 최소 건수가 0인 경계와 부동소수점 오차에 유의한다. 무작위 시뮬레이션 없이 계산한다.

예를 들어 `collection_probability(3, Quota(2, 1), 0.5)`는 0.375다. 위험 요청이 첫째, 둘째, 셋째 중 한 곳에만 있는 세 가지 배열이 가능하고 각 확률은 1/8이다.

```bash
uv run --frozen python labs/42_collection/collection_demo.py --case tiny --probability
uv run --frozen pytest -q labs/42_collection/test_collection_contract.py -k "joint_probability or invalid_size or invalid_rate"
```

## 2. 위험 비율에 불확실성이 있을 때 최소 수집량 찾기

```python
def plan_collection(study: Study) -> CollectionPlan: ...
```

입력은 `Study(quota, low, high, target_pct, budget)`이다.

| 필드 | 의미 |
| --- | --- |
| quota | 첫 번째 함수와 같은 두 집단의 최소 건수 |
| low, high | 가능한 위험 비율의 양 끝점. 0 ≤ low ≤ high ≤ 1, 같은 값도 허용 |
| target_pct | 두 수량을 동시에 확보할 목표 확률. 1~99의 int로 입력하며 95는 0.95를 뜻한다 |
| budget | 수집 가능한 평가 대상 건수. 0~10,000의 int |

입력은 `Study` 인스턴스여야 한다. 건수와 확률의 자료형 검사는 첫 번째 함수와 같다. 잘못된 입력은 모든 예외 상황보다 먼저 `ValueError`로 거부한다.

직접 작성한 `collection_probability`를 사용한다. 주어진 n에 대해 가능한 위험 비율 전체에서 가장 낮은 확보 확률을 기준으로 삼는다. 이항분포가 고정된 연속 정수 구간에 들어갈 확률은 p가 변할 때 내부에서 최솟값이 더 낮아지지 않는다. 두 끝점을 비교하면 충분하다. **정상과 위험의 목표가 다를 수 있으므로 낮은 쪽 비율만 검사하지 않는다.**

이 최저 확률은 수집량이 커져도 감소하지 않는다. 0~10,000건에서 목표 **이상**을 처음 달성하는 정수 n을 찾는다. 예산은 탐색의 상한이 아니다. 정수 이분 탐색을 권장한다. 반올림 전 확률을 비교하며 목표와의 절대 차이가 `TARGET_TOL`(1e-10) 이하이면 동점으로 인정한다. 반환 확률의 테스트 허용 절대 오차는 1e-9다.

`CollectionPlan(minimum, at_budget, at_minimum, previous, status)`의 확률 필드는 모두 0~1 단위의 최저 확률이다.

- `minimum`은 최소 수집량, `at_budget`은 현재 예산에서의 확률이다. 예산과 최소 수집량이 다를 수 있다.
- `at_minimum`과 `previous`는 최소 수집량과 그보다 한 건 적을 때의 확률이다. 최소 수집량이 0이면 `previous=None`이다.
- 답이 없으면 `minimum`, `at_minimum`, `previous`가 모두 `None`이다. 이 경우에도 `at_budget`은 계산한다.

| 우선순위 | status | 조건 |
| --- | --- | --- |
| 1 | `impossible` | 양수로 필요한 집단이 가정 범위 내 어떤 비율에서는 절대 나오지 않는다 |
| 2 | `out_of_range` | 그 외에 10,000건까지 목표 달성이 불가능하다. 두 최소 건수의 합이 10,000을 넘는 경우도 포함한다 |
| 3 | `over_budget` | 최소 수집량은 찾았지만 현재 예산을 초과한다 |
| 4 | `within_budget` | 최소 수집량이 예산 이하다 |

확률이 매우 작아 0으로 표시되는 경우가 있다. `impossible`은 집단의 실제 발생 가능성으로 판단한다.

```python
plan_collection(Study(Quota(2, 1), 0.5, 0.5, 75, 3))
# CollectionPlan(5, 0.375, 0.78125, 0.625, "over_budget")

plan_collection(Study(Quota(408, 408), 0.5, 0.5, 95, 816))
# CollectionPlan(873, 0.02792299035, 0.95041629473, 0.94648812384, "over_budget")
```

## 3. 직접 작성할 테스트

[test_collection_custom.py](test_collection_custom.py)에 데모와 다른 가정을 사용한다. 기대값은 작은 예시를 손으로 계산하거나 독립적인 검산값을 사용한다.

- `test_swapping_groups_preserves_probability`에서 서로 다른 양의 최소 건수와 0.5 이외의 내부 확률을 정한다. 정상과 위험을 바꾸고 p를 1−p로 바꿔도 확률이 같은지 확인한다. 0과 1 사이의 구체적인 기대값도 함께 검증한다.
- `test_wider_rate_interval_can_exceed_budget`에서 최소 건수, 목표와 예산은 유지한다. 고정 비율일 때 예산 안에서 가능하던 계획이 그 값을 포함하는 더 넓은 범위에서는 예산을 초과하는 예시를 만든다. 두 최소 수집량과 상태, 예산에서의 확률이 목표보다 높은지 또는 낮은지 검증한다.

## 4. 제출 전 확인

```bash
uv run --frozen ruff format labs/42_collection/collection.py labs/42_collection/test_collection_custom.py
uv run --frozen ruff check labs/42_collection
uv run --frozen pytest -q labs/42_collection
uv run --frozen python labs/42_collection/collection_demo.py --case balanced --check
uv run --frozen python labs/42_collection/collection_demo.py --case uncertain --check
uv run --frozen python labs/42_collection/collection_demo.py --case rare --check
```

데모에는 `balanced`, `uncertain`, `scarce`, `rare`, `absent`, `one-error`, `many-held`, `tiny`가 있다. 모두 가상 조건이고 `release_evidence`는 false다. 실제 배포 승인, 외부 요청 수집이나 모델 추론은 실행하지 않는다.
