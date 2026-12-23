# 실습 57 · 새 주문은 어떤 조건에서 새로울까?

실습 56은 기존 합성 주문 48건에서 미해결 두 건을 회복했다. 그 주문으로 재질의 방법을 정했으므로 같은 표본에서의 성적만으로 일반화 여부를 판단할 수 없다. 이번 실습에서는 **새 평가 후보의 조건을 과거 자료와 비교하고 독립 검토를 시작해도 되는지 판단**한다.

예를 들어 서로 다른 상품의 질문 두 개가 모두 구매 4일 뒤의 반품이라면 질문은 달라도 두 판본의 수치 조건은 같을 수 있다. 주문 중복 검사와 수치 조건 비교 결과를 따로 보존한다.

## 시작하기

저장소 루트에서 Python 3.12와 uv를 사용한다. [제출한 함수](../../src/rule_replay/holdout/exposure.py)는 [실습 모듈](exposure.py)과 [비공개 검증](../../src/rule_replay/holdout/retry_review.py)에서 함께 사용한다. [직접 작성한 검사](test_exposure_custom.py)는 서로 다른 주문에 있는 조건과 차단 우선순위를 확인한다. 공개 예제에는 정답, 모델 출력, 비공개 주문이 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/57_retry_holdout/test_exposure_setup.py
uv run --frozen python labs/57_retry_holdout/exposure_demo.py
```

[자료형과 검증 함수](../../src/rule_replay/holdout/retry_pool.py)는 준비되어 있다. [실습 51의 분리 검사](../../src/rule_replay/holdout/return_split.py)가 주문 계열, 시각, 질문의 겹침을 검사한다. 이번에 작성할 코드는 그 검사 결과와 수치 조건만 받는다.

## 1. classify_exposure(history, target)

`history`는 과거 주문의 `Profile` 튜플이고 `target`은 후보 한 건의 `Profile`이다. 먼저 제공된 `validate_exposure(history, target)`으로 검사한다. 잘못된 입력은 `ValueError`다.

각 Profile은 v7과 v8의 [WindowFacts](../../src/rule_replay/experiments/policy_focus.py)를 담는다. 두 조건은 경과량, 기한, 단위, 경계 포함 여부, 적용 확실성 **다섯 필드가 모두 같아야** 일치한다. 단위를 변환하지 않는다. 같은 판본끼리만 비교한다. 과거 주문은 v8이 None일 수 있다. 이때 v7은 비교에 쓰고 v8은 일치로 세지 않는다. 후보는 두 값이 모두 필요하다.

| 반환 문자열 | 조건 |
| --- | --- |
| `paired` | 같은 과거 주문 한 건에서 v7과 v8이 모두 일치 |
| `recombined` | 두 판본 모두 일치한 적이 있지만 서로 다른 과거 주문에만 존재 |
| `v7_only` | v7만 일치한 적이 있음 |
| `v8_only` | v8만 일치한 적이 있음 |
| `unseen` | 두 판본 모두 일치한 적이 없음 |

과거 자료에 같은 조건이 여러 번 있어도 된다. 한쪽만 일치한 주문보다 뒤에 완전히 일치하는 주문이 있어도 `paired`다. 검증용 가상 자료는 분류 규칙을 각각 시험하기 위해 실제 두 정책에서 함께 나오기 어려운 조합도 포함한다. 주어진 필드를 그대로 비교한다.

```python
from exposure_demo import days
from rule_replay.holdout.retry_pool import Profile

first, second = days(4), days(11)
history = (first, second)
classify_exposure(history, first)  # "paired"
classify_exposure(history, Profile(first.v7, second.v8))  # "recombined"
classify_exposure(history, days(4, transition=True))  # "v7_only"
classify_exposure(history, days(19))  # "unseen"
```

## 2. audit_holdout(history, candidates, quota=8)

`candidates`는 `Candidate(order_id, group, profile, status)` 튜플이다. 먼저 `validate_batch(history, candidates, quota)`로 입력을 검사한다. 중복 ID와 미등록 구간, 잘못된 상태, 불완전한 후보, 비어 있는 입력, 양의 정수가 아닌 목표 수는 `ValueError`다. 후보의 구간과 상태는 제공된 값을 사용한다.

모든 후보를 처음 주어진 과거 자료와 비교한다. **먼저 처리한 후보를 과거 자료에 추가하지 않는다.** 차단과 검토 대상도 모든 집계에 넣는다. 입력 순서에 따라 결과가 달라지면 안 된다.

### 구간별 Coverage

`STRATA`에 적힌 순서대로 6개를 모두 반환한다. 비어 있는 구간의 값은 모두 0이다.

| 필드 | 세는 단위 |
| --- | --- |
| group | 지정된 구간 이름 |
| n | 해당 구간의 주문 수 |
| distinct_pairs | 해당 구간에서 서로 다른 Profile 수 |
| paired, recombined, v7_only, v8_only, unseen | 1절 각 분류에 속한 주문 수. 다섯 수의 합은 n |

### 전체 Report

| 필드 | 의미 |
| --- | --- |
| groups | 구간별 Coverage 튜플 |
| blocked, review | 각 상태에 해당하는 주문 수 |
| novel_v8 | 과거 v8에 같은 조건이 없었던 주문 수. `v7_only`와 `unseen`이 해당 |
| distinct_novel_v8 | 위 주문에서 서로 다른 v8 WindowFacts의 수. 구간과 v7이 달라도 v8 조건이 같으면 전체에서 한 번만 셈 |
| decision | 아래 우선순위에 따른 판단 |
| release_evidence | 항상 False |

1. 차단 주문이 있으면 `blocked`.
2. 차단 없이 검토 대상이 있으면 `review`.
3. 6개 구간 중 하나라도 주문 수가 quota와 다르거나 새 v8 조건이 없으면 `incomplete`. 초과도 불일치다. 다른 구간의 부족을 상쇄하지 않는다.
4. 나머지는 `ready`. 검토자가 정답을 작성할 준비가 됐다는 뜻이다. 성능 검증과 배포 승인은 별도다.

수치가 과거와 같다는 이유만으로 주문을 차단하지 않는다. 표본 안에 새 v8 조건을 포함하자는 기준은 이번 회차의 설계 선택이다. 이 기준만으로 표본의 독립성이나 대표성이 보장되지는 않는다.

### 공개 데모 예상 결과

[가상 후보 6건](exposure_demo.py)은 설명을 위해 구간별 목표를 1로 둔다. 실제 회차의 기본값은 8이다.

```python
Report(
    groups=(
        Coverage("general_0_7", 1, 1, paired=1),
        Coverage("general_8_14", 1, 1, paired=1),
        Coverage("general_15_plus", 1, 1, v7_only=1),
        Coverage("transition", 1, 1, v7_only=1),
        Coverage("fresh_to_48h", 1, 1, paired=1),
        Coverage("fresh_after_48h", 1, 1, unseen=1),
    ),
    blocked=0,
    review=0,
    novel_v8=3,
    distinct_novel_v8=3,
    decision="ready",
    release_evidence=False,
)
```

## 3. 직접 작성할 검사와 실행 순서

1. 한 후보의 두 조건이 서로 다른 과거 주문에 존재할 때와 같은 과거 주문에 존재할 때를 비교한다. 과거 자료를 뒤집어도 두 판정이 각각 유지되는지 확인한다.
2. 서로 다른 주문이 같은 새 v8 조건을 공유하도록 구성한다. 차단과 검토 대상도 함께 넣고 `novel_v8`, `distinct_novel_v8`, 상태별 건수와 최종 결정을 확인한다.

```bash
uv run --frozen pytest -q labs/57_retry_holdout/test_exposure_contract.py -k classify
uv run --frozen pytest -q labs/57_retry_holdout/test_exposure_contract.py -k audit
uv run --frozen pytest -q labs/57_retry_holdout/test_exposure_custom.py
uv run --frozen python labs/57_retry_holdout/exposure_demo.py --check
uv run --frozen ruff format --check src/rule_replay/holdout/exposure.py labs/57_retry_holdout
uv run --frozen ruff check labs/57_retry_holdout
uv run --frozen pytest -q labs/57_retry_holdout
```

준비 47개, 단일 분류 41개, 전체 감사 49개, 직접 작성 2개로 총 **139개 검사**가 기본 CI에 포함된다. 고정 회차에서 v8의 새 조건 18개가 확인돼 [독립 검토 준비](../../docs/verification.md#실습-57--선택적-재질의-독립-평가-준비)를 마쳤다. 독립 검토와 모델 평가는 별도 단계다.
