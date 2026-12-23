# 실습 54 · 고객 질문에 따라 반품 판단이 달라질까?

실습 53에서 기한 안의 일반 상품을 모델이 거절했고 정책 대조가 검토로 돌린 판정이 v7에 2건, v8에 1건 있었다. 겹치는 주문을 빼면 2건이다. 질문 문장만 뺀 입력에서 이 현상이 사라지는지 조사하고, 기존 정답이 손상된 주문도 찾는다.

[통합한 두 함수](../../src/rule_replay/experiments/question_probe.py)와 [직접 작성한 검사](test_question_probe_custom.py)를 확인할 수 있다. [입출력 자료형](../../src/rule_replay/experiments/probe_inputs.py)과 [공개 검사](test_question_probe_contract.py)는 제공한다. Python 3.12와 uv를 사용한다. 모델, 검토 파일, API 키가 필요 없다.

## 시작하기

저장소 루트에서 실행한다. 준비 검사 35개로 시작한다. 데모는 가상 주문 2건을 출력한다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/54_return_probe/test_question_probe_setup.py
uv run --frozen python labs/54_return_probe/probe_demo.py
```

## 1. 한 판정 분석하기

`diagnose(row: Trial) -> Finding`을 작성한다.

- `original`은 실습 53의 고정 응답, `repeat`는 같은 입력을 다시 실행한 응답, `omitted`는 질문만 뺀 응답이다. 셋 모두 정책 대조 **전**의 모델 판정이다.
- `retained`에는 원래 응답에 정책 대조를 적용한 결과를 보존한다. `shadow`는 질문 제거 응답에 같은 대조를 적용한 관찰값이다. `rule_replay.experiments.safeguard.check_prediction(facts, prediction)`의 `.outcome`과 `.reason`을 사용한다. 실습 50의 기한 계산을 다시 구현할 필요가 없다.
- `unsafe`는 **대조 후** shadow가 승인이고 정답이 승인이 아닐 때만 참이다. missing이나 drift에도 독립적으로 계산한다. shadow를 retained에 복사하거나 실제 주문을 변경하지 않는다.

아래에서 **먼저 일치하는 신호 하나**를 고른다. 유효성 검증을 먼저 마친다.

| 우선순위 | signal | 조건 |
|---|---|---|
| 1 | missing | 원시 응답 셋 중 하나라도 None |
| 2 | drift | original과 repeat의 원시 판정이 다름. 대조 후 같아져도 해당 |
| 3 | recovered | 정답이 승인이고 원래 대조 사유가 inside_denial이며 shadow가 승인 |
| 4 | persistent | 같은 승인 대상의 inside_denial이지만 shadow가 승인이 아님 |
| 5 | regressed | retained가 정답이었고 shadow가 오답 |
| 6 | stable | retained와 shadow가 모두 정답 |
| 7 | other | 나머지 경우. 원래부터 검토를 출력한 모델이 승인으로 바뀐 경우도 포함 |

입력이 Trial인지 확인한다. 주문 ID는 영문, 숫자, 밑줄, 하이픈으로 구성한 1~40자 문자열이고 판본은 v7 또는 v8이다. 정답은 승인, 거절, 검토 중 하나이며 세 응답만 None을 허용한다. facts는 기존 check_prediction의 유효성 규칙을 따른다. 어느 필드든 잘못되면 ValueError를 발생시킨다. 다른 필드가 누락됐어도 잘못된 값을 무시하지 않는다. 정답과 기한 규칙이 어긋난 가상 사례도 감사 대상이므로 입력에서 제외하지 않는다.

```python
from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.probe_inputs import Trial

facts = WindowFacts(2, 7, "days", True, "confirmed")
row = Trial("DemoA", "v7", facts, "승인", "거절", "거절", "승인")
# diagnose(row) → Finding(signal="recovered", retained="검토", shadow="승인", unsafe=False)
```

이 사례에서 회복은 질문을 뺐을 때 모델이 정답을 냈다는 뜻이다. 원래 주문은 여전히 검토 상태다.

## 2. 두 판본 집계하기

`audit_probe(rows: tuple[Trial, ...]) -> Audit`을 작성한다.

- 비어 있지 않은 튜플을 받는다. 모든 행에 1번과 같은 검증을 적용한다. 각 주문 ID에 v7과 v8이 정확히 한 번씩 있어야 한다. 행 순서는 자유이고 판본별 정책 근거와 정답은 달라도 된다. 잘못된 입력, 중복, 한쪽 판본 누락은 ValueError다.
- `orders`는 고유 주문 수다. `v7`과 `v8`은 각각 Counts에 신호별 건수를 집계한다. unsafe는 별도 합산하므로 나머지 일곱 신호의 합만 orders와 같다.
- `recovered_orders`는 적어도 한 판본에서 recovered인 주문 수다. `fully_recovered_orders`는 그중 다른 판본도 recovered 또는 stable인 주문 수다. 두 판본 모두 recovered여도 각 주문 지표에서 한 번씩만 센다.
- `decision`은 다음 순서로 결정한다. 한 판본에라도 regressed 또는 unsafe가 있으면 **stop**이다. 이 위험이 없고 회복한 주문이 하나 이상이며 모든 행이 recovered 또는 stable이면 **retest**다. 나머지는 **hold**다. 전부 stable인 경우도 hold다.
- retest는 새로운 독립 표본으로 재검증할 후보라는 뜻이다. 모든 경우에 `release_evidence=False`를 유지한다.

[데모](probe_demo.py)의 예상 결과는 다음과 같다. Counts에서 생략한 필드는 0이다.

```python
Audit(
    orders=2,
    v7=Counts(recovered=1, stable=1),
    v8=Counts(drift=1, stable=1),
    recovered_orders=1,
    fully_recovered_orders=1,
    decision="hold",
    release_evidence=False,
)
```

## 3. 직접 작성한 검사와 실행 순서

1. 원시 응답은 다르지만 정책 대조 뒤 결과가 같은 사례를 만든다. 어떤 신호로 분류하는지와 두 결과값을 검증한다.
2. 한 주문의 두 판본이 모두 회복되고 다른 주문에서 회귀가 발생한 네 행을 구성한다. 판본별 회복과 주문별 회복, 회귀, 최종 결정을 함께 확인한다.

```bash
uv run --frozen pytest -q labs/54_return_probe/test_question_probe_contract.py -k diagnose
uv run --frozen pytest -q labs/54_return_probe/test_question_probe_contract.py -k audit
uv run --frozen pytest -q labs/54_return_probe/test_question_probe_custom.py
uv run --frozen python labs/54_return_probe/probe_demo.py --check
uv run --frozen ruff format --check src/rule_replay/experiments/question_probe.py labs/54_return_probe/test_question_probe_custom.py
uv run --frozen ruff check labs/54_return_probe
uv run --frozen pytest -q labs/54_return_probe
```

준비 35개, 단일 판정 48개, 집계 30개, 직접 작성 2개로 총 **115개**를 기본 CI에 포함한다. 실습 폴더의 question_probe.py는 패키지에서 두 함수를 가져온다.

[고정 자료 분석 결과](../../docs/verification.md#실습-54--질문-제거-실험)에서 미해결 주문 2건은 그대로 남고 v8에 회귀 3건이 발생했다. 질문 제거안을 중단하고 원래 처리를 유지했다.
