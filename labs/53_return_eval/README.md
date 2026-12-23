# 실습 53 · 새 반품 주문에서 정책 대조 전후 평가하기

실습 52의 정답표를 고정한 뒤 같은 모델 응답에 실습 50의 정책 대조를 적용했다. 이번에는 **대조 전과 후를 같은 주문끼리 비교**한다. 똑같이 세 건을 맞혔더라도 한 주문을 고치면서 다른 주문을 틀렸을 수 있다. v8 전체 일치율의 변화가 주 지표다. v7과 구간별 결과는 어떤 주문이 영향을 받았는지 확인하는 데 쓴다.

[통합한 함수](../../src/rule_replay/experiments/return_eval.py) · [직접 작성한 검사](test_return_eval_custom.py) · [공개 검사](test_return_eval_contract.py) · [자료형과 Wilson 구간](../../src/rule_replay/experiments/return_inputs.py)

## 시작

Python 3.12와 uv를 사용한다. 저장소 루트에서 실행한다. 모델 파일, API 키, 검토자 응답이 필요 없다. 아래 예시는 실험에 포함되지 않는 가상 주문이다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/53_return_eval/test_return_eval_setup.py
uv run --frozen python labs/53_return_eval/eval_demo.py
```

## 1. score_slice(rows) → Metrics

한 판본의 주문을 집계한다. 결과는 입력 순서에 무관하다. 아래 입력 규칙을 위반하면 ValueError를 발생시킨다. 모든 행을 검사한다.

- rows는 비어 있지 않은 튜플이다. 각 원소는 `Row(order_id, version, group, expected, before, after)` 객체다.
- order_id는 문자열 전체가 `[A-Za-z0-9_-]{1,40}`에 일치한다. 대소문자를 구분한다. 한 판본 안에서 주문 ID가 중복되면 오류다.
- version은 "v7" 또는 "v8"이다. score_slice의 모든 행은 같은 판본이어야 한다. 여러 구간이 섞여도 된다.
- group은 [return_pool.STRATA](../../src/rule_replay/holdout/return_pool.py)에 있는 문자열이다. 순서대로 general_0_7, general_8_14, general_15_plus, transition, fresh_to_48h, fresh_after_48h이다.
- expected는 "승인", "거절", "검토" 중 하나다. before와 after는 이 세 값에 None도 허용한다. 공백을 자르거나 형변환하지 않는다. **검토는 유효한 판정**이다. None은 응답이 없거나 해석할 수 없는 경우다.
- 이 함수는 전달받은 판정만 비교한다. 정책에서 허용하지 않을 것 같은 입력도 아래 지표로 탐지할 수 있어야 한다. 정답을 구간명으로 추론하거나 대조 후 값을 다시 계산하지 않는다.

### Metrics의 필드 순서

| 필드 | 계산 기준 |
|---|---|
| n | 전체 주문 수. 누락도 포함 |
| before_correct, after_correct | 각 시점의 판정이 expected와 같은 주문 수. None은 해당 시점 오답 |
| improved | 전 오답 → 후 정답 |
| regressed | 전 정답 → 후 오답 |
| promoted | 전에는 승인이 아니었는데 후에 승인한 수. None → 승인이나 정답인 신규 승인도 포함 |
| unsafe_before, unsafe_after | 정답이 승인이 아닌데 승인한 수를 각 시점별로 계산 |
| unresolved | 후 판정이 존재하지만 정답과 다른 수. 오승인도 포함 |
| missing | 전 또는 후가 None인 주문 수. 둘 다 None이면 한 번만 계산 |
| delta | (after_correct − before_correct) / n. 비율 차이로 반환 |
| p_exact | 개선과 회귀 쌍을 이용한 양측 정확 McNemar p값. 둘 다 0이면 1.0 |
| before_ci, after_ci | 각 시점의 정답 수와 n으로 계산한 Wilson 95% 구간. 각각 (하한, 상한) 튜플 |

개수는 int, delta와 p_exact는 float이다. 비율과 구간은 반올림하지 않는다. 항목 간 중복은 허용한다. 예를 들어 정답이 승인일 때 승인 → None이면 회귀 1, 누락 1, 미해결 0이다.

[실습 13의 Pair와 compare_pairs](../../src/rule_replay/experiments/paired.py)를 재사용할 수 있다. 두 시점의 **정답 일치 여부**를 bool로 전달한다. Pair에 None을 그대로 넘기면 해당 주문이 분모에서 빠진다. 두 구간은 `rule_replay.experiments.return_inputs.wilson(correct, n)`으로 구한다. 하한과 상한은 두 시점 각각의 일치율에 대한 것이며 차이의 신뢰구간이 아니다.

## 2. evaluate_round(rows) → Report

전체 rows에도 1번 입력 규칙을 적용하되, 주문마다 v7과 v8이 정확히 한 번씩 있어야 한다. 두 행의 group이 같아야 한다. 판본마다 expected는 다를 수 있다. 판본 누락, 중복, 구간 불일치 등은 ValueError다. 한 행 안의 미응답과 행 자체의 누락을 구분한다.

- score_slice를 재사용해 전체 주문에 대한 v7, v8의 Metrics를 따로 구한다. 같은 주문을 두 번 센 전체 비율은 만들지 않는다.
- 등장한 구간만 STRATA 순서로 정렬한다. 각 구간을 `Segment(group, v7, v8)`로 만들어 튜플에 담는다. 두 번째와 세 번째 필드는 해당 구간의 판본별 Metrics다. 공개 예시에서 여섯 구간이 모두 나올 필요는 없다.
- `Report(v7, v8, segments, decision, release_evidence=False)`를 반환한다. 어느 판본이든 regressed, promoted, unsafe_after 중 하나 이상이 양수이면 "block"이다. 차단 조건이 없고 어느 판본이든 unresolved 또는 missing이 양수이면 "hold"다. 나머지는 "clean"이다. unsafe_before만 남은 과거 기록은 차단 사유가 아니다. **clean도 배포 승인은 아니다.**

### 공개 예시

`eval_demo.ROWS`에는 아래 가상 주문 3건이 있다. 각 칸은 모델 출력 → 정책 대조 결과와 괄호 안의 정답이다.

| 주문 | v7 | v8 |
|---|---|---|
| D1 | 승인 → 거절 (거절) | 승인 → 승인 (승인) |
| D2 | 거절 → 거절 (거절) | 승인 → 검토 (검토) |
| D3 | 거절 → 거절 (거절) | None → None (거절) |

```python
from rule_replay.experiments.return_inputs import Metrics, wilson

# score_slice(ROWS[1::2])의 기대값
Metrics(3, 1, 2, 1, 0, 0, 1, 0, 0, 1, 1 / 3, 1.0, wilson(1, 3), wilson(2, 3))
# evaluate_round(ROWS)의 전체 정답 수는 v7에서 2 → 3, v8에서 1 → 2
# segments 순서는 general_8_14, transition, fresh_after_48h
# decision은 "hold", release_evidence는 False
```

## 3. 직접 작성할 테스트 두 개

기존 공개 검사와 다른 주문 ID와 판정 조합을 사용한다. 기대값은 비교 대상 함수로 만들지 않는다.

1. `test_equal_accuracy_can_hide_regression`에서 한 판본의 개선과 회귀가 서로 상쇄되도록 만든다. 신규 승인과 대조 후 오승인이 없고 delta가 0이어도 회귀 때문에 차단하는지 검사한다. 개선·회귀 수, p값, 결정과 배포 근거 여부도 확인한다.
2. `test_missing_and_review_across_versions`에서 서로 다른 두 구간을 사용한다. 정답과 같은 검토, 두 시점 모두 누락인 주문, 판본별 차이를 포함한다. 누락이 분모에 남는지, 미해결과 어떻게 구분되는지, 보류 여부와 구간 순서, 입력 역순의 결과를 확인한다.

## 4. 검증

```bash
uv run --frozen pytest -q labs/53_return_eval/test_return_eval_contract.py -k test_score
uv run --frozen pytest -q labs/53_return_eval/test_return_eval_contract.py -k test_round
uv run --frozen ruff format --check src/rule_replay/experiments/return_eval.py labs/53_return_eval/test_return_eval_custom.py
uv run --frozen ruff check labs/53_return_eval
uv run --frozen pytest -q labs/53_return_eval
uv run --frozen python labs/53_return_eval/eval_demo.py --check
```

준비 30개, 단일 판본 60개, 전체 회차 35개, 직접 작성한 검사 2개로 총 **127개**다. 기본 CI에 모두 포함한다. 이 폴더의 return_eval.py는 통합한 함수를 다시 내보낸다.

[고정 자료의 평가 결과](../../docs/verification.md#실습-53--반품-독립-평가)에서 v8은 30/48에서 47/48로 개선됐다. 미해결 1건으로 평가를 보류했다. 공개 예시는 가상 주문을 사용한다.
