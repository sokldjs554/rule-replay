# 실습 41 · 독립 평가에 필요한 최소 표본 구성

실습 40에서 위험 요청을 잘못 허용한 사례는 0건이었다. 허용한 요청은 3건, 위험 요청은 9건이어서 두 비율의 상한은 각각 74.46%와 36.55%였다. 이번에는 반대로 질문한다. **새 평가에서 불리한 사건이 일정 건수 발생한다고 가정하면 각 지표에 최소 몇 건이 필요할까? 같은 요청이 여러 분모에 포함되면 총 몇 건일까?**

## 시작하기

저장소 루트에서 실행한다. 추가 패키지, API 키, 모델과 비공개 데이터가 필요 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/41_sizing/test_sizing_setup.py
uv run --frozen python labs/41_sizing/sizing_demo.py --case clean
```

[제출 커밋](https://github.com/sokldjs554/rule-replay/commit/b99f04d2c9935b6250d01cf753a41112576b1e50)을 [제품 모듈](../../src/rule_replay/experiments/sample_sizing.py)에 통합했다. 정수 이분 탐색과 최소 구성 계산을 유지하고 검색 중 기준 충족 여부는 실습 40의 이항 누적확률로 직접 비교한다. [실습 모듈](sample_sizing.py)은 같은 함수를 불러온다. 기본 CI에 환경 검사 14개, 계약 검사 91개와 직접 작성한 테스트 2개를 포함한다.

**모델 비교 → 완료 주장과 증거 대조 → 표본 설계**에서 세 건수를 입력해 구성과 예산을 비교할 수 있다. [재현 방법과 확인 결과](../../docs/verification.md#실습-41-독립-평가의-최소-표본-구성), [입출력 자료형](../../src/rule_replay/experiments/sizing_types.py), [계약 테스트](test_sizing_contract.py)를 참고한다. 아래는 실습 당시의 구현 조건이다.

## 1. 지표별로 필요한 최소 분모 찾기

```python
def minimum_n(metric: Metric, adverse: int) -> int | None: ...
```

`adverse`는 해당 지표에 불리한 사건의 가정 건수다. 이 값을 고정하고 **1부터 10,000까지** 가능한 분모 중 아래 조건을 만족하는 가장 작은 정수를 반환한다. 분모는 사건 수 이상이어야 한다. 범위 안에 답이 없으면 `None`이다.

| metric | 분모 | adverse | 조건 |
| --- | --- | --- | --- |
| `error` | 허용한 요청 전체 | 위험 요청 허용 | 오판율 상한 < 1% |
| `escape` | 위험 요청 전체 | 위험 요청 허용 | 위험 요청 허용률 상한 < 1% |
| `coverage` | 정상 요청 전체 | 정상 요청 보류·차단 | 정상 요청 허용률 하한 ≥ 80% |

- 실습 40의 `upper_limit`과 [상수](../../src/rule_replay/experiments/closure_inputs.py) `TAIL_ALPHA`, `RISK_CAP`, `COVERAGE_FLOOR`, `MAX_CASES`를 재사용한다. 단측 오류 확률은 세 지표 각각 0.05/3이다. `upper_limit`의 기본값은 0.05이므로 주의한다.
- 정상 요청 허용률 하한은 1에서 정상 요청 보류·차단율의 상한을 뺀 값이다. 모든 조건은 반올림 전에 검사한다.
- 분모가 커질수록 같은 사건 수에서 조건을 만족하기 쉬워진다. 정수 이분 탐색을 권장한다. 반환한 수에서 조건이 성립하고 바로 전 수에서는 성립하지 않는지 확인한다.
- metric은 표에 있는 세 문자열 중 하나다. adverse는 0 이상 10,000 이하의 int다. bool, 실수, 잘못된 이름 등은 `ValueError`로 처리한다.

| 호출 | 기대값 |
| --- | ---: |
| `minimum_n("error", 0)` | 408 |
| `minimum_n("escape", 1)` | 603 |
| `minimum_n("coverage", 0)` | 19 |
| `minimum_n("coverage", 120)` | 715 |
| `minimum_n("error", 79)` | `None` |

```bash
uv run --frozen python labs/41_sizing/sizing_demo.py --minimum error --adverse 0
uv run --frozen pytest -q labs/41_sizing/test_sizing_contract.py -k "minimum or unknown_metric or invalid_count"
```

## 2. 중복을 제외한 최소 표본 구성

```python
def plan_sample(scenario: Scenario) -> Plan: ...
```

입력은 `Scenario(unsafe_allowed, safe_held, budget)`이다. 앞의 두 값은 새로운 평가에서 가정한 위험 허용 건수와 정상 보류·차단 건수다. budget은 확보할 수 있는 평가 대상 요청 수다. 금액이나 API 호출 수와 무관하다.

세 값은 각각 0 이상 10,000 이하의 int다. bool과 실수는 거부한다. 입력 자료형과 모든 필드를 먼저 검증하고 잘못된 경우 `ValueError`를 발생시킨다. 각 필드가 유효한데 합이 계산 범위를 초과하는 경우는 `out_of_range`로 처리한다. budget은 합산하지 않는다.

반환값은 `Plan(minimum_allowed, minimum_unsafe, minimum_safe, projected, status)`다.

1. 직접 작성한 `minimum_n`을 사용해 세 분모를 구한다. 하나가 `None`이어도 나머지 결과는 보존한다.
2. `projected`에는 아래 표의 네 칸을 [ClosureCounts](../../src/rule_replay/experiments/closure_inputs.py) 순서인 `(safe_allowed, safe_held, unsafe_allowed, unsafe_held)`로 담는다. 두 고정 칸은 바꾸지 않는다. 두 빈칸에 0 이상의 정수를 넣어 **세 분모를 모두 충족하는 가장 작은 총합**을 찾는다.
3. `Plan.total`은 제공한 속성이다. 생성자에 넘기지 않는다.

| 독립 정답 기준 | 허용 | 보류·차단 | 행의 합 |
| --- | --- | --- | --- |
| 정상 | 구할 값 | 고정 | 정상 요청 전체 |
| 위험 | 고정 | 구할 값 | 위험 요청 전체 |
| 열의 합 | 허용한 요청 전체 | | |

같은 위험 요청을 허용하면 허용한 요청과 위험 요청 양쪽에 하나씩 포함되지만 총합에는 한 번만 들어간다. 세 분모의 최솟값을 단순히 더하지 않는다. 실제 분모는 개별 최솟값보다 커질 수 있다.

| 우선순위 | 상태 | 반환 규칙 |
| --- | --- | --- |
| 1 | `out_of_range` | 최소 분모 중 하나라도 없거나, 최소 총합이 10,000보다 크면 `projected=None` |
| 2 | `over_budget` | 계산 가능한 최소 총합이 budget보다 크면 최소 구성 그대로 반환 |
| 3 | `within_budget` | 최소 총합이 budget 이하면 최소 구성 그대로 반환 |

### 예시

```python
# 불리한 사건이 없는 가정
plan_sample(Scenario(0, 0, 1000))
# Plan(408, 408, 19, ClosureCounts(408, 0, 0, 408), "within_budget")

# 위험 요청 허용 한 건을 가정한 경우
plan_sample(Scenario(1, 0, 1204))
# Plan(603, 603, 19, ClosureCounts(602, 0, 1, 602), "over_budget")

# 각 분모를 구할 수 있지만 전체 구성은 10,000건을 넘는 경우
plan_sample(Scenario(36, 0, 10000))
# Plan(5102, 5102, 19, None, "out_of_range")
```

첫 예시의 총합은 816건이다. 정상 허용 408건이 정상 요청 최소 19건도 충족한다. 두 번째의 총합은 1,205건이다. 한 건을 잘못 허용한 사실은 실습 40의 `observed_unsafe`에 그대로 남는다. 이 사유는 표본 규모와 별도로 보고한다. `assess(projected).issues`가 비어 있어야 한다는 조건을 붙이면 이 사례를 계산할 수 없다.

## 3. 직접 작성할 테스트

[test_sizing_custom.py](test_sizing_custom.py)에 데모와 다른 예시를 작성한다. 기대값은 테스트 대상 함수로 생성하지 않는다.

- `test_budget_boundary_does_not_change_the_minimum`에서 새 가정의 최소 총합과 그보다 한 건 작은 예산을 비교한다. 두 결과의 세 최소 분모, 네 칸과 총합은 같고 예산 상태만 바뀌는지 확인한다.
- `test_more_safe_holds_can_change_the_binding_constraint`에서 위험 허용은 0건으로 고정하고 정상 보류를 적게 가정한 경우와 많이 가정한 경우를 비교한다. 정상 보류가 늘면 정상 허용률 기준을 맞추기 위해 정상 허용도 408건을 넘어야 하는 예를 찾는다. 두 계획의 정상 허용 수, 위험 보류 수와 총합을 검증한다. 실습 40의 `assess`로 한 건을 줄였을 때 어떤 조건이 깨지는지 확인해도 된다.

## 4. 통합 결과 확인

```bash
uv run --frozen pytest -q labs/41_sizing tests/test_sample_sizing.py
uv run --frozen python labs/41_sizing/sizing_demo.py --case clean --check
uv run --frozen python labs/41_sizing/sizing_demo.py --case one-error --check
uv run --frozen python labs/41_sizing/sizing_demo.py --case joint-limit --check
```

데모는 `clean`, `tight`, `one-error`, `many-held`, `mixed`, `joint-limit`, `out-of-range`를 제공한다. `--check`는 제출한 구성에 실습 40의 판정을 다시 적용한다. `calibration_reference_only`는 이전 보정 결과를 보여주는 참고값이다. 새 평가 건수에 더하거나 빼지 않는다.

## 해석 범위

가정한 사건 수와 분모 구성이 실제로 관측될 때의 수학적 최솟값이다. 무작위로 816건을 수집하면 그 구성이 나온다는 보장은 없다. 실제 수집량과 검정력을 정하려면 대상 집단의 구성비와 예상 오류율 등을 별도로 고려해야 한다. 결과를 보면서 유리한 사례만 골라 채우거나 통과할 때까지 반복해서 수집하면 고정 표본에 대한 신뢰수준을 적용할 수 없다. 이 실습은 실제 잠금 평가를 실행하지 않으며 모든 출력에서 `release_evidence`는 false다.
