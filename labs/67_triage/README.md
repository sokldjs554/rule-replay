# 실습 67 · 남은 검토의 자동 복구와 담당자 이관

실습 66에서 확정한 66건은 다시 처리하지 않는다. 합성 주문 11개에 14가지 상황을 적용한 기본 154건 중 검토로 남은 **88건**만 분류한다. 이전 요청의 재시도 한도는 다음 단계에서도 이어진다.

| 이전 사유 | 건수 | 이번 실험의 처리 기준 |
| --- | ---: | --- |
| 다른 접수 키가 이미 있음 · occupied | 22 | 담당자에게 이관 |
| 주문 버전이 달라짐 · changed | 22 | 담당자에게 이관 |
| 재시도 소진 · exhausted | 11 | 담당자에게 이관 |
| 주문 없음 · missing | 11 | 담당자에게 이관 |
| 승인 근거 부족 · unverified | 11 | 담당자에게 이관 |
| 첫 조회 당시 잠금 · locked | 11 | 승인 근거와 남은 재시도 횟수가 허용하면 조건부 접수 후보 |

잠금이 풀리는 사이 다른 요청이 주문을 차지할 수 있다. 조건부 접수가 변경한 행이 0개여도 내 요청이 이미 저장돼 있을 수 있다. 반대로 접수 응답을 받았어도 올바른 원장 근거가 없으면 확정할 수 없다.

## 시작

저장소 루트에서 실행한다. 기본 과정에는 Docker, API 키, 외부 모델 호출이 필요 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/67_triage/test_triage_setup.py
uv run --frozen python labs/67_triage/triage_demo.py --replay
```

환경 검사 39개가 통과한다. `--check`가 없으면 실행기가 미리 정한 순서로 접수와 조회를 재현한다. 환경 검사 수치는 제출 함수의 성과가 아니다.

아래는 최초 과제의 요구사항이다. [제출한 함수](../../src/rule_replay/experiments/triage.py)를 패키지로 옮겨 [triage.py](triage.py)에서 불러온다. [직접 작성한 회귀 테스트](test_triage_custom.py)까지 모두 기본 CI에서 검사한다. [입력과 반환형](../../src/rule_replay/experiments/triage_inputs.py) · [검증 결과](../../docs/verification.md#실습-67-남은-검토의-자동-복구와-담당자-이관)

## 1. 자동 복구 대상 분류

`plan_review(review: Review) -> Plan`

`review.intent`는 원래 접수 요청, `review.prior`는 이전 판정, `review.retries`는 **이미 사용한** 재시도 횟수다. `validate_review(review)`로 먼저 검증한다. 잘못된 입력은 `ValueError`로 전파한다. 실습 66에서 이미 처리한 `timeout`은 입력 범위 밖이다. 0과 1만 유효한 정수 횟수이며 불리언은 허용하지 않는다.

다음 순서에서 처음 해당하는 계획을 반환한다.

| 순서 | 조건 | 계획 |
| --- | --- | --- |
| 1 | `review.intent.route`가 `Route("승인", "verified")`와 다름 | `Plan("handoff", "unverified")` |
| 2 | 이전 사유가 locked 이외의 유효한 사유 | `Plan("handoff", review.prior.reason)` |
| 3 | locked이며 이미 1회 재시도함 | `Plan("handoff", "exhausted")` |
| 4 | locked이며 재시도 0회 | `Plan("recover", "locked")` |

`Route`는 `rule_replay.experiments.preflight_inputs`에서 제공한다. 예를 들어 경쟁 요청이 접수됐고 이전 재시도도 소진됐다면 구체적인 원인인 `occupied`를 보존한다.

```bash
uv run --frozen pytest -q labs/67_triage/test_triage_contract.py -k test_plan
```

이 단계에서는 26개가 통과하면 된다.

## 2. 조건부 접수와 원장 확인

`recover_once(review: Review, claim: Claim, read: Read) -> Outcome`

처리 전에 두 콜백 모두 호출 가능한지 검사한다. 이관할 경우에도 잘못된 콜백은 `ValueError`다. `plan_review`를 사용한다. 이관이면 두 콜백 모두 실행하지 않고 `Outcome("handoff", 계획의 사유)`를 반환한다.

자동 복구 후보는 인자 없이 `claim()`을 한 번만 호출한다. 원래 주문과 버전이 일치하고 접수 키가 비어 있을 때만 같은 요청 키를 저장한다. 이 조건부 변경과 DB 연결은 실행기가 제공한다. 직접 SQL을 작성하거나 접수 기회를 추가하지 않는다.

| 접수 응답 | 처리 |
| --- | --- |
| `True` 또는 `False` | 각각 행 변경 또는 변경 없음. 두 경우 모두 `read()` 한 번 |
| `TimeoutError` | 커밋 여부가 불명확하므로 `read()` 한 번 |
| `BlockingIOError` | 잠금이 지속됨. 조회 없이 `Outcome("handoff", "locked")` |
| 다른 반환형 | 조회 없이 `ValueError`. 정수 0과 1도 형식 오류 |

조회는 인자 없이 실행한다. 조회 중 `TimeoutError`는 `Outcome("handoff", "timeout")`, `BlockingIOError`는 `Outcome("handoff", "locked")`다. 두 콜백의 다른 예외는 그대로 전파한다. 추가 접수나 조회는 허용하지 않는다.

조회 결과는 먼저 `validate_proof(proof)`로 검증한다. 응답 자체가 `None`이면 형식 오류다. 유효한 응답은 아래 순서에서 처음 해당하는 사유로 `Outcome("handoff", 사유)`를 반환한다.

| 순서 | 조건 | 사유 |
| --- | --- | --- |
| 1 | 출처가 replica | `not_primary` |
| 2 | binding이 원래 주문과 다름 | `wrong_order` |
| 3 | state가 None | `missing` |
| 4 | 소유자가 존재하고 원래 키와 다름 | `occupied` |
| 5 | 소유자가 없고 버전이 원래와 같음 | `empty` |
| 6 | 소유자가 없고 버전이 달라졌거나, 원래 키지만 버전이 정확히 한 단계 증가하지 않음 | `changed` |

기준 원장의 같은 주문에서 원래 키와 `intent.revision + 1`이 모두 확인되면 `Outcome("confirm", "matched")`다.

### 예제 입력과 출력

`rule_replay.experiments.triage_trial`의 `example()`은 원래 버전 7, 승인 확인 완료, 이전 사유 locked, 사용한 재시도 0회인 `Review`를 반환한다. `State`는 `rule_replay.experiments.reservation_inputs`에 있다.

| 예제 입력 | 기대 결과 |
| --- | --- |
| `plan_review(example())` | `Plan("recover", "locked")` |
| 접수 변경 없음, 기준 원장에 같은 주문과 키로 버전 8 저장 | `Outcome("confirm", "matched")` |
| 접수 응답 유실, 같은 주문의 버전 7에 소유자 없음 | `Outcome("handoff", "empty")` |
| 접수 변경 성공, 조회는 시간 초과 | `Outcome("handoff", "timeout")` |

## 3. 직접 작성할 회귀 테스트

- `test_lock_after_a_retry_must_not_reset_budget`에서 예제의 재시도 횟수를 1로 바꾼다. 결과가 exhausted 이관이며 두 콜백 모두 호출되지 않았는지 검사한다.
- `test_lost_reply_with_other_owner_is_not_my_receipt`에서 접수 중 시간 초과 후 기준 원장에 같은 주문, 버전 8, 다른 키가 보이게 한다. occupied 이관과 인자 없는 접수 1회 후 조회 1회의 순서를 검증한다.

`dataclasses.replace`와 `unittest.mock.Mock`, `call`을 활용할 수 있다. 다른 키는 원래 키와 다른 64자리 소문자 16진 문자열이어야 한다.

## 제출 전 확인

```bash
uv run --frozen pytest -q labs/67_triage
uv run --frozen python labs/67_triage/triage_demo.py --replay --check
uv run --frozen ruff check labs/67_triage
uv run --frozen ruff format --check labs/67_triage
```

환경 39개, 제공한 계약 104개, 직접 작성한 테스트 2개를 합한 **145개**가 통과했다. 아래 기대값과 두 환경의 실제 판정이 일치했다.

| 고정 입력 출처 | 기본 기대값 | 별도 대조 기대값 |
| --- | --- | --- |
| 0.5B | 8건 중 확정 1, 이관 7 | 12건 중 확정 2, 이관 10 |
| 1.5B | 80건 중 확정 10, 이관 70 | 120건 중 확정 20, 이관 100 |

대조 132건은 잠금 후보마다 12개 조건을 따로 재현한다. 같은 키로 선접수된 경우와 응답을 잃었지만 커밋된 경우만 대조 확정 대상이다. 실습 66까지의 기본 확정 건수에 대조 결과를 더하지 않는다.

Docker가 있다면 `uv run --frozen python labs/67_triage/triage_demo.py --postgres --replay --check`로 일회용 PostgreSQL 17에서도 재생할 수 있다. 운영 주문과 연결하지 않는다.
