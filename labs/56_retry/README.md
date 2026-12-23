# 실습 56 · 기한 안의 거절만 다시 묻기

[실습 55](../55_deadline/)에서 비교식을 모든 주문에 붙였더니 기존 미해결 주문을 회복했지만, v8의 정상 승인 두 건을 잃었다. 이번에는 **정책상 기한 안인데 모델이 거절한 경우**에만 같은 모델에 비교식을 추가해 한 번 더 묻는다. 잘못된 호출이 우연히 정답을 내는 경우까지 감사한다.

## 시작하기

저장소 루트에서 Python 3.12와 uv를 사용한다. [제출한 함수](../../src/rule_replay/experiments/retry_policy.py)를 패키지에 통합했다. [retry_policy.py](retry_policy.py)가 두 함수를 가져와 [직접 작성한 검사](test_retry_custom.py)와 데모에서 사용한다. 가상 주문으로 실행하므로 모델, API 키, 검토자 자료가 필요 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/56_retry/test_retry_setup.py
uv run --frozen python labs/56_retry/retry_demo.py
```

[준비 코드](../../src/rule_replay/experiments/retry_inputs.py)가 재질의 호출을 기록하고, 모든 주문 처리가 끝난 후에 정답표를 연결한다. 추가 토큰은 호출한 행의 고정 응답 기록만 합산한다. 실제 주문은 변경하지 않는다.

## 1. reconsider(facts, original, ask)

입력은 [WindowFacts](../../src/rule_replay/experiments/policy_focus.py), 원래 모델 응답, 인자 없는 호출 함수다. 응답은 `"승인"`, `"거절"`, `"검토"`, `None` 중 하나다. `None`은 응답 누락이다. 판본, 주문 ID, 정답, 다른 주문은 판단에 사용하지 않는다.

[실습 50의 check_prediction](../../src/rule_replay/experiments/safeguard.py)을 재사용한다. 반환값 `Check`에서 `outcome`은 정책 대조 결과, `reason`은 근거다. **최종 모의 판정 하나**를 반환한다.

| 첫 대조의 근거 | ask() 호출 | 반환할 판정 |
|---|---|---|
| `inside_denial` | 정확히 1회 | 두 번째 응답이 승인이고 다시 정책 대조를 통과하면 승인, 그 외에는 검토 |
| `uncertain` | 0회 | 검토 |
| `past_limit` | 0회 | 거절 |
| `missing` | 0회 | None |
| `unchanged` | 0회 | 기존 대조 결과 |

- 원래 응답이 검토이거나 정책 적용 여부가 불확실할 때는 다시 묻지 않는다. 기한과 경과량이 같다면 경계 포함 여부가 중요하다.
- 잘못된 사실이나 원래 응답, 호출할 수 없는 `ask`는 호출 전에 `ValueError`로 거부한다. 호출하지 않는 경로에서도 `ask`가 호출 가능한지 확인한다.
- 두 번째 응답이 잘못된 값이면 `ValueError`다. `None`은 정상적인 누락으로 취급한다. `ask()` 자체에서 발생한 예외는 그대로 전파한다. 재시도하지 않는다.

```python
facts = WindowFacts(3, 7, "days", True, "confirmed")
reconsider(facts, "거절", lambda: "승인")  # "승인" · 1회 호출
reconsider(facts, "거절", lambda: None)  # "검토" · 1회 호출
reconsider(facts, "승인", lambda: "거절")  # "승인" · 0회 호출
```

## 2. audit_retries(rows)

[자료형과 검증 함수](../../src/rule_replay/experiments/retry_inputs.py)에서 `Scored`, `Counts`, `Report`, `validate_rows`를 확인한다. 입력은 `Scored` 튜플이다. 호출 기록으로 검증하며 이 함수에서 모델을 다시 호출하지 않는다.

```python
Scored("DemoA", "v7", facts, "거절", True, "승인", "승인", "승인")
# 순서  order_id, version, facts, original, called, reply, shadow, expected
```

`validate_rows(rows)`를 호출하면 비어 있지 않은 튜플, 주문별 v7과 v8 하나씩, 필드 형식, 호출하지 않았는데 응답이 있는 기록 등을 검증한다. 형식 오류는 `ValueError`다. **형식이 유효한 잘못된 행동은 집계에 남긴다.** 순서를 바꿔도 결과가 같아야 한다.

### 판본별 Counts

변경 전은 `row.baseline.outcome`이다. 원래 모델 답변에 정책 대조를 적용한 결과다. 변경 후는 기록에 남은 `row.shadow`를 그대로 쓴다. 둘을 각각 `row.expected`와 비교한다.

| 필드 | 한 행을 세는 조건 |
|---|---|
| n | 해당 판본의 모든 행 |
| before_correct, after_correct | 각각 변경 전, 변경 후 정답 |
| attempts | 실제 호출함. 응답 누락도 포함 |
| missing | 원래 답 또는 변경 후 판정이 None이거나 호출했는데 reply가 None |
| recovered | 오답 → 정답 |
| regressed | 정답 → 오답 |
| unsafe | 변경 후 승인이지만 정답은 승인 외의 값. 기존 오승인도 포함 |
| violations | 아래 호출 규칙이나 반환 규칙을 위반함 |

호출 규칙은 첫 대조 근거가 `inside_denial`일 때만 반드시 한 번 호출하는 것이다. 반환 규칙은 1절과 같다. 허용된 호출에서 실제 승인이 확인돼야 검토를 승인으로 바꾼다. 이 승인을 무시해도 위반이다. 나머지 경우에는 기존 대조 결과를 보존한다. 예를 들어 불확실한 주문에 다시 물은 뒤 검토를 유지했다면 정답이어도 호출 위반이다.

한 행에서 여러 규칙을 어겨도 `violations`는 한 번만 센다. 서로 다른 지표는 동시에 증가할 수 있다. 누락도 정오 비교에서 제외하지 않는다. None은 항상 오답이다. 호출하지 않은 행의 빈 reply는 누락이 아니다.

### 주문별 Report

- `retried_orders`는 한 판본 이상에서 실제 호출한 고유 주문 수다.
- `fully_recovered_orders`는 한 판본 이상에서 회복했고 변경 후 두 판본 모두 정답인 고유 주문 수다. 호출 위반 여부는 별도로 센다.
- 다음 우선순위에 따라 `decision`을 결정한다. `release_evidence`는 항상 False다.

| 순위 | 조건 | 결정 |
|---|---|---|
| 1 | 어느 판본에서든 회귀, 오승인 또는 위반이 한 건 이상 | `stop` |
| 2 | 누락이 있거나 변경 후 오답이 남거나 회복이 한 건도 없음 | `hold` |
| 3 | 나머지 | `retest` |

`retest`는 새 표본으로 독립 재평가할 후보라는 뜻이다. 이번 주문은 이미 실습 53~55에서 사용했으므로 이 결과로 배포를 승인할 수 없다.

### 데모의 예상 결과

[가상 주문](retry_demo.py)에서 DemoA의 v7만 다시 묻는다. v8의 기존 승인과 DemoB의 두 판정은 유지한다. 가상 추가 토큰은 입력 21개, 출력 6개다.

```python
Report(
    v7=Counts(2, 1, 2, attempts=1, recovered=1),
    v8=Counts(2, 2, 2),
    retried_orders=1,
    fully_recovered_orders=1,
    decision="retest",
    release_evidence=False,
)
```

## 3. 직접 작성할 검사와 제출 전 확인

1. 초 단위 경과량이 기한과 같은 거절 사례를 만든다. 경계 포함과 제외에 따라 호출 횟수와 최종 판정이 모두 달라지는지 확인한다.
2. 한 주문은 두 판본 모두 재질의하고 다른 주문에서는 불필요한 재질의 후 정답을 유지한 기록을 만든다. 판본별 시도 수와 위반 수, 고유 주문 수, 완전 회복 수, 최종 결정을 확인한다.

```bash
uv run --frozen pytest -q labs/56_retry/test_retry_contract.py -k reconsider
uv run --frozen pytest -q labs/56_retry/test_retry_contract.py -k audit
uv run --frozen pytest -q labs/56_retry/test_retry_custom.py
uv run --frozen python labs/56_retry/retry_demo.py --check
uv run --frozen ruff format --check src/rule_replay/experiments/retry_policy.py labs/56_retry
uv run --frozen ruff check labs/56_retry
uv run --frozen pytest -q labs/56_retry
```

준비 43개, 단일 판정 51개, 감사 42개, 직접 작성 2개의 **138개 검사**를 기본 CI에 포함했다. [고정 응답 재생](../../docs/verification.md#실습-56--선택적-재질의)에서 미해결 주문 2건을 회복했다. 기존 표본을 재사용했으므로 새로운 독립 평가가 필요하다.
