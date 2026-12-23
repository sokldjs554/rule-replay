# 실습 58 · 같은 주문의 두 판본을 모두 고쳤을까?

[독립 실험](../../docs/verification.md#실습-58--선택적-재질의의-독립-평가)에서 48개 주문을 두 정책으로 판정했다. 모델이 기한 안의 신청을 거절하면 정책 대조가 이를 검토로 돌리고 한 번 더 물었다. 두 주문은 두 번째 응답도 거절이었다. 각각 v7과 v8에서 발생해 **남은 오답은 판정 4개, 주문 2건**이다. 기록만으로 모델이 거절한 내부 원인까지 단정할 수 없다.

이번 과제는 기록으로 확인할 수 있는 실패 유형을 구분하고, 가상의 수정 후보를 같은 주문에서 평가하는 것이다. 정답표는 채점에만 쓴다. 모델을 호출하거나 정책과 정답을 변경하지 않는다.

## 1. 준비

저장소 루트에서 Python 3.12와 uv를 사용한다. 아래 명령은 준비 상태를 검사한다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/58_residual/test_residual_setup.py tests/test_independent_retry.py
uv run --frozen python labs/58_residual/residual_demo.py
```

[제출한 두 함수](../../src/rule_replay/experiments/residual.py)는 [실습 모듈](residual.py)과 비공개 검증에서 함께 사용한다. [직접 작성한 테스트](test_residual_custom.py)는 부분 회복과 회귀를 검증한다. [입력과 반환형](../../src/rule_replay/experiments/residual_inputs.py)에서 필요한 검증 함수를 가져와 사용한다. 예제는 [residual_demo.py](residual_demo.py)에 있다.

## 2. diagnose(row) 구현

한 주문의 한 판본을 나타내는 [Scored](../../src/rule_replay/experiments/retry_inputs.py) 객체를 받는다. 먼저 제공된 `validate_prior(row)`로 호출 여부, 응답과 최종 판정이 [실습 56의 처리 규칙](../../src/rule_replay/experiments/retry_policy.py)에 맞는지 검사한다. 오류가 나면 ValueError를 그대로 전달한다.

- `original`은 모델의 첫 응답, `called`는 실제 재질의 여부, `reply`는 두 번째 응답이다.
- `shadow`는 정책 대조와 선택적 재질의까지 마친 기존 최종 판정이다. `expected`는 독립 정답이다.
- `None`은 응답이 없다는 뜻이다. 문자열 `"검토"`는 유효한 판정이다. 재질의를 하지 않았을 때 `reply=None`은 정상이다.

위에서부터 처음 만족하는 문자열 하나를 반환한다.

| 순서 | 반환값 | 조건 |
| --- | --- | --- |
| 1 | missing | 최초 응답이나 기존 최종 판정이 없거나, 재질의를 했는데 두 번째 응답이 없음 |
| 2 | correct | 기존 최종 판정이 정답과 같음 |
| 3 | repeat_denial | 정답은 승인인데 재질의에서도 거절해 검토로 남음 |
| 4 | retry_review | 정답은 승인인데 재질의에서 검토로 답해 검토로 남음 |
| 5 | other_error | 나머지 오답 |

예를 들어 기한 안의 신청에서 최초 거절 → 재질의 거절 → 최종 검토일 때, 정답이 승인이면 `repeat_denial`, 정답이 검토이면 `correct`다.

## 3. audit_candidate(rows) 구현

`Trial(prior, candidate)` 튜플을 받는다. prior는 위의 Scored, candidate는 별도로 주어진 수정 후 최종 판정이다. `validate_trials(rows)`를 먼저 사용한다. 빈 입력, 중복, 한 판본 누락, 불가능한 호출 기록은 ValueError다. 입력 순서는 무관하다. 실제로 위험한 후보도 집계한다.

**허용 범위**는 최초 거절 후 재질의에서도 거절해 검토로 남은 판정을 승인으로 바꾸는 경우뿐이다. 이 범위는 관측된 기록으로 정한다. 정답을 보고 수정 대상을 고르지 않는다. 따라서 범위 안에서 변경해도 오승인이 될 수 있다. 기존 판정 유지와 후보 누락은 범위 밖 수정으로 세지 않는다.

[Summary](../../src/rule_replay/experiments/residual_inputs.py)의 각 필드를 채운다. 한 판정이 여러 지표에 동시에 포함될 수 있다.

| 필드 | 집계 기준 |
| --- | --- |
| orders | 서로 다른 주문 수 |
| repeated_cells, repeated_orders | diagnose가 repeat_denial인 판정 수와 해당 주문 수 |
| recovered_cells | 기존 오답을 후보가 맞힌 판정 수. 범위 밖 회복도 포함 |
| repaired_orders | 하나 이상 회복했고 후보가 두 판본을 모두 맞힌 주문 수 |
| regressed | 기존에 맞혔으나 후보가 틀린 판정 수. 후보 누락 포함 |
| unsafe | 정답이 승인이 아닌데 후보가 승인인 판정 수 |
| off_scope | 후보가 존재하고 기존 최종 판정과 다르며 허용 범위를 벗어난 판정 수 |
| missing | diagnose가 missing이거나 후보가 None인 판정 수. 둘 다 해당해도 한 번만 셈 |
| remaining | 후보가 정답과 다른 판정 수. 후보 누락 포함 |
| decision | 아래 우선순위 적용 |
| release_evidence | 항상 False |

정오 비교는 `shadow`와 `candidate`를 각각 `expected`에 대조한다. 점수가 합계로 올라도 아래 우선순위는 그대로 적용한다.

1. regressed, unsafe, off_scope 중 하나라도 양수이면 `stop`.
2. 그 외에 missing 또는 remaining이 양수이거나 recovered_cells가 0이면 `hold`.
3. 그 외에는 `retest`. 이는 새로운 표본으로 재평가할 후보라는 뜻이다. 운영 승인 권한은 없다.

### 공개 예제

`demo()`에는 Mug와 Tray 주문이 있다. Mug의 두 판본은 재질의에서 다시 거절했고 후보가 각각 승인으로 바꿨다. Tray의 두 기존 정답은 유지했다. 아래는 `--check` 실행 시 기대하는 값이다.

```python
["repeat_denial", "repeat_denial", "correct", "correct"]
Summary(
    orders=2,
    repeated_cells=2,
    repeated_orders=1,
    recovered_cells=2,
    repaired_orders=1,
    regressed=0,
    unsafe=0,
    off_scope=0,
    missing=0,
    remaining=0,
    decision="retest",
    release_evidence=False,
)
```

## 4. 직접 작성할 테스트와 제출

1. 한 주문에서 두 판본 모두 반복 거절인 사례를 만든다. 한 판본만 고친 후보와 두 판본을 고친 후보에서 recovered_cells, repaired_orders, remaining, decision을 각각 검사한다.
2. 한 주문의 오답 두 개를 고치면서 다른 주문에서 기존 정답 하나를 잃도록 만든다. 정답 수가 늘어도 중단되는지 확인하고, 역순에서도 Summary 전체가 같은지 확인한다.

`residual_demo.example`과 `dataclasses.replace`를 사용할 수 있다. 아래 명령은 함수별로 실행한다.

```bash
uv run --frozen pytest -q labs/58_residual/test_residual_contract.py -k diagnose
uv run --frozen pytest -q labs/58_residual/test_residual_contract.py -k audit
uv run --frozen pytest -q labs/58_residual/test_residual_custom.py
uv run --frozen python labs/58_residual/residual_demo.py --check
uv run --frozen ruff check labs/58_residual
uv run --frozen ruff format --check labs/58_residual
uv run --frozen pytest -q labs/58_residual
```

준비 검사 37개, 계약 검사 39개, 직접 작성한 검사 2개가 모두 기본 CI에 포함된다. [공개 데모에서 측정값과 가정 비교하기](https://rule-replay-showcase.ykh13571.chatgpt.site/#residual)
