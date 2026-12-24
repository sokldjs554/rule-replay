# 실습 59 · 반복 거절을 고칠 근거가 충분할까?

실습 58에서 일반 상품 두 주문을 모델이 두 번 거절했다. 두 신청 모두 기한 안이었지만 v7과 v8에서 각각 검토로 남았다. 이번 실습에서는 **원래 주문 시각과 정책 조항으로 기한을 다시 계산하고 실행 기록과 일치할 때만 승인 후보를 제안**한다.

## 1. 시작하기

저장소 루트에서 Python 3.12와 uv를 사용한다. 공개 예제만으로 과제를 끝낼 수 있다. API 키, 모델, 검토자 파일은 필요 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/59_corroboration/test_corroboration_setup.py
uv run --frozen python labs/59_corroboration/corroboration_demo.py
```

제출한 [두 함수](../../src/rule_replay/experiments/corroboration.py)를 [실습 모듈](corroboration.py)에서 불러온다. [직접 작성한 테스트](test_corroboration_custom.py)도 함께 실행한다. [입력 형식과 검증 함수](../../src/rule_replay/experiments/corroboration_inputs.py), [가상 예제](corroboration_demo.py), [제공 검사](test_corroboration_contract.py)를 참고한다.

| 객체 | 역할 |
| --- | --- |
| Source | 시간대가 있는 구매·수령·신청 시각, 정책 시행일과 소급 조건, 선택된 조항의 기준 시점·단위·기한·경계 포함 여부 |
| Trace | 기존 수치 조건 facts, 최초 응답 original, 재질의 여부 called, 재질의 응답 reply, 기존 최종 판정 shadow |
| binding | 같은 주문·상품·정책·조항인지 연결하는 키. 두 값의 일치 여부만 검사한다. |
| Proposal | 제안한 최종 판정 outcome과 사유 reason |

주문 ID, 질문, 정답, 다른 판본의 결과를 함수에 전달하지 않는다. 예제의 날짜나 7일·14일 같은 상수를 외워서 분기하지 않는다.

## 2. rebuild_window(source) 구현

입력은 Source 하나다. 먼저 제공된 `validate_source(source)`로 형식과 시각 순서를 검사한다. 잘못된 입력의 ValueError는 그대로 전달한다. 정상적인 입력에서 아래 규칙에 따라 [WindowFacts](../../src/rule_replay/experiments/policy_focus.py) 또는 None을 반환한다.

**적용 여부**는 모두 한국 날짜로 비교한다. `rule_replay.models.KST`를 사용할 수 있다. 시행일 당일을 포함한다.

| 조건 | 처리 |
| --- | --- |
| 신청일이 시행일 전 | None |
| 구매일이 시행일 당일 또는 이후 | confirmed |
| 시행일 전 구매, existing_orders | confirmed |
| 시행일 전 구매, new_orders_only | None |
| 시행일 전 구매, unspecified | uncertain |

기한 계산의 기준이 수령 시각이어도 소급 적용은 구매일로 판단한다. uncertain인 경우에도 수치는 계산한다.

**기한 계산**에서 anchor가 purchase이면 구매 시각, receipt이면 수령 시각이 시작점이다. 끝은 requested다.

- calendar_day는 시작과 끝을 각각 한국 날짜로 바꿔 달력 일수 차이를 구한다. unit은 days, limit은 조항의 일수 그대로다.
- elapsed_hour는 시작과 끝을 각각 UTC로 변환한 후 실제 경과 초를 구한다. unit은 seconds, limit은 조항의 시간 수를 초로 변환한 값이다. 시각에 소수점 이하가 있어도 차이가 정수 초이면 유효하다. 경과량이 정수 초가 아니면 반올림이나 버림 없이 None을 반환한다.
- inclusive는 조항의 값을 그대로 보존한다. 기한이 지났어도 수치를 반환한다. 이 단계에서는 승인 여부를 판단하지 않는다.
- 실행 기록의 facts를 복사하거나 기존 `policy_focus.project`를 호출하지 않고 별도로 계산한다.

예를 들어 한국 시각 1월 3일 23시 55분 구매, 1월 5일 00시 05분 신청은 달력 기준 2일이다. 공개 예제의 신선식품은 연습용 24시간 조항으로 정확히 경계에 걸린다.

```python
rebuild_window(SOURCE)  # WindowFacts(2, 7, "days", True, "confirmed")
rebuild_window(FRESH)  # WindowFacts(86400, 86400, "seconds", True, "confirmed")
```

## 3. propose(trace, source) 구현

먼저 `validate_trace(trace)`를 호출한다. source가 None이 아니면 수정 대상 여부와 관계없이 `validate_source(source)`로 검사한다. 형식이 잘못됐거나 실행할 수 없는 호출 기록이면 ValueError다. 정상적인 입력은 다음 표의 위에서부터 처음 맞는 조건에 따라 Proposal을 반환한다.

**수정 대상**은 최초 응답이 거절이고 실제 재질의를 했으며 두 번째 응답도 거절이고 기존 최종 판정이 검토인 경우뿐이다. 재질의가 없거나 응답이 누락되거나 두 번째 응답이 검토면 수정 대상에서 제외한다.

| 우선순위 | 조건 | outcome | reason |
| --- | --- | --- | --- |
| 1 | 수정 대상이 아님 | trace.shadow 그대로. None도 유지 | unchanged |
| 2 | source가 None | 검토 | missing_source |
| 3 | 두 binding이 다름 | 검토 | wrong_source |
| 4 | rebuild_window 결과가 None 또는 적용 여부가 confirmed가 아님 | 검토 | unconfirmed |
| 5 | 복원한 다섯 필드 중 하나라도 trace.facts와 다르거나 기한 밖임 | 검토 | conflict |
| 6 | 위 조건에 해당하지 않음 | 승인 | corroborated |

기한 안은 inclusive가 참이면 경과량이 기한 이하, 거짓이면 기한 미만이다. 두 계산 모두 기한 안이어도 경과량, 기한, 단위, 경계 포함 여부, 적용 여부를 각각 확인한다. 원자료가 없는 경우와 원자료 형식이 잘못된 경우의 처리를 구분한다.

```python
propose(TRACE, SOURCE)  # Proposal("승인", "corroborated")
propose(TRACE, None)  # Proposal("검토", "missing_source")
propose(TRACE, FRESH)  # Proposal("검토", "wrong_source")
propose(TRACE, replace(SOURCE, limit=8))  # Proposal("검토", "conflict")
```

## 4. 직접 작성한 테스트와 재현

[데모](corroboration_demo.py)의 객체와 `dataclasses.replace`를 사용해도 된다.

1. 수령 기준 조항에서 구매일은 시행일 전, 수령일은 시행일 당일로 둔다. 소급 조건만 unspecified에서 existing_orders로 바꿔 복원한 적용 여부와 후보의 outcome, reason을 비교한다.
2. 연결 키와 기한은 유지하고 신청 시각만 바꾼다. 두 계산 모두 기한 안이지만 경과량이 다르면 검토로 남는지, 원래 시각에서는 승인 후보가 되는지 검사한다.

```bash
uv run --frozen pytest -q labs/59_corroboration/test_corroboration_contract.py -k rebuild
uv run --frozen pytest -q labs/59_corroboration/test_corroboration_contract.py -k propose
uv run --frozen pytest -q labs/59_corroboration/test_corroboration_custom.py
uv run --frozen python labs/59_corroboration/corroboration_demo.py --check
uv run --frozen ruff check labs/59_corroboration
uv run --frozen ruff format --check labs/59_corroboration
uv run --frozen pytest -q labs/59_corroboration
```

준비 검사 52개, 기한 복원 26개, 후보 제안 45개, 직접 작성 2개로 **125개**를 기본 CI에서 실행한다.

[비공개 재생 코드](../../src/rule_replay/experiments/corroboration_trial.py)로 96개 제안을 만든 뒤 독립 정답표와 대조했다. 기존 정답 92개를 유지하고 두 주문의 오답 4개를 회복했다. [근거 대조 데모](https://rule-replay-showcase.ykh13571.chatgpt.site/#corroboration)에서 네 조건을 바꿔 검토로 남는 경우를 확인할 수 있다. 두 계산은 같은 원자료에 의존하므로 원자료 자체의 오류까지 검증할 수 없다. [재현 절차](../../docs/verification.md)와 별개로 새로운 주문에서 독립 평가가 필요하다.
