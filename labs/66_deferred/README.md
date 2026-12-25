# 실습 66 · 시간 초과 접수의 읽기 전용 재확인

실습 65에서 접수가 저장됐는데도 조회 시간 초과로 22건을 검토로 남겼다. 이때 접수를 다시 요청하면 중복 처리 위험이 있다. 이번에는 기존 주문을 **최대 한 번 읽어서** 확정할 근거가 충분한지 판단한다.

## 시작

저장소 루트에서 실행한다. 기본 과정은 Docker, API 키, 새 모델 호출 없이 동작한다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/66_deferred/test_deferred_setup.py
uv run --frozen python labs/66_deferred/deferred_demo.py --replay
```

환경 검사 35개를 포함해 총 126개 테스트가 있다. 아래는 최초 과제의 요구사항이다. 제출한 [두 함수](../../src/rule_replay/experiments/deferred.py)는 패키지로 옮겼고 [deferred.py](deferred.py)에서 같은 함수를 불러온다. [직접 작성한 테스트](test_deferred_custom.py)와 함께 기본 CI에서 실행한다. 데모 명령은 `--check`를 붙여야 제출 함수를 실행한다. [검증 결과](../../docs/verification.md#실습-66-시간-초과-접수의-읽기-전용-재확인)

## 1. 조회 계획

`plan_check(ticket: Ticket, elapsed_ms: int) -> Plan`

[deferred_inputs.py](../../src/rule_replay/experiments/deferred_inputs.py)의 `validate_ticket(ticket, elapsed_ms)`로 먼저 검증한다. 이전 판정은 실습 65의 최종 판정이어야 하며, 경과 시간은 0 이상의 정수다. 불리언 등 잘못된 입력에는 `ValueError`를 낸다.

`ticket.intent.route`가 `Route("승인", "verified")`이고 이전 판정 `ticket.prior`가 `Decision("review", "timeout")`일 때만 대상이다. 다른 경우는 시각과 관계없이 `Plan("skip")`이다.

| 대상의 경과 시간 | 반환값 |
| --- | --- |
| 500ms 미만 | `Plan("wait", OPEN_MS - elapsed_ms)` |
| 500ms 이상 5,000ms 이하 | `Plan("read")` |
| 5,000ms 초과 | `Plan("expire")` |

기준점은 이전 판정을 내린 시각이다. `OPEN_MS`와 `CLOSE_MS`는 실험용 상수이며 운영 SLA와 무관하다. 실제 시계나 sleep을 쓰지 않는다. 대기 이외에는 `wait_ms`를 기본값 0으로 둔다.

```bash
uv run --frozen pytest -q labs/66_deferred/test_deferred_contract.py -k test_plan
```

위 명령은 시간 경계 10개만 확인한다. 대상 선별과 잘못된 입력은 다음 단계의 호출 횟수와 함께 검사한다.

## 2. 한 번만 읽고 판정하기

`verify_later(ticket: Ticket, elapsed_ms: int, read: Read) -> Result`

어떤 계획이든 `read`가 호출 가능하지 않으면 `ValueError`를 낸다. `plan_check`의 결과에 따라 처리한다.

| 계획 | 결과 | 조회 횟수 |
| --- | --- | --- |
| skip | `Result("keep", "unchanged")`로 기존 확정 또는 검토 유지 | 0 |
| wait | `Result("wait", "too_early", plan.wait_ms)` | 0 |
| expire | `Result("review", "expired")` | 0 |
| read | 인자 없이 `read()`로 받은 증거를 아래 순서대로 검사 | 1 |

조회 중 `TimeoutError`는 `Result("review", "timeout")`, `BlockingIOError`는 `Result("review", "locked")`로 처리한다. 다른 예외는 그대로 전파한다. 재조회, 접수, DB 직접 접근은 하지 않는다.

응답은 먼저 `validate_evidence(evidence)`로 검증한다. 응답 자체가 `None`이면 형식 오류다. 주문이 없을 때는 유효한 응답 안의 `state`만 `None`이다. 형식 오류는 `ValueError`로 전파한다. 유효한 응답은 아래에서 처음 해당하는 사유로 `Result("review", 사유)`를 반환한다.

| 순서 | 조건 | 사유 |
| --- | --- | --- |
| 1 | 출처가 기준 원장(primary)이 아닌 복제본(replica) | `not_primary` |
| 2 | 주문 식별값 binding이 ticket.intent.binding과 다름 | `wrong_order` |
| 3 | observed_ms가 조회 시작(elapsed_ms)보다 이르거나 CLOSE_MS를 초과함 | `out_of_window` |
| 4 | state가 없음 | `missing` |
| 5 | state.owner가 None | `unclaimed` |
| 6 | state.owner가 ticket.intent.key와 다름 | `other_owner` |
| 7 | state.revision이 ticket.intent.revision + 1과 다름 | `wrong_version` |

모두 통과하면 `Result("confirm", "matched")`다. 동일 키라도 버전이 두 번 이상 증가했다면 확정할 수 없다. 조회 시작과 응답 관측 시각은 같은 기준점을 쓴다.

### 예제

`rule_replay.experiments.deferred_trial`의 `ticket = example()`은 원래 버전 7인 조회 대상이다. `receipt(ticket)`은 같은 주문과 키, 버전 8, 관측 시각 1,025ms인 기준 원장 응답이다.

| 입력 | 기대 결과 |
| --- | --- |
| `plan_check(ticket, 499)` | `Plan("wait", 1)` |
| `verify_later(ticket, 1000, lambda: receipt(ticket))` | `Result("confirm", "matched")` |
| 5,000ms에 시작해 5,001ms에 응답 관측 | `Result("review", "out_of_window")` |
| 1,000ms에 시작해 1,025ms에 복제본에서 같은 접수 관측 | `Result("review", "not_primary")` |

## 3. 직접 작성할 회귀 테스트

마지막 두 예제를 각각 `test_last_millisecond_response_arrives_late`와 `test_matching_key_from_replica_cannot_confirm`에 작성한다. 두 테스트 모두 반환값 전체와 인자 없는 조회가 정확히 한 번 발생했는지 검증한다. `receipt(ticket, observed_ms=...)`, `dataclasses.replace`, `unittest.mock.Mock`을 활용할 수 있다.

## 제출 전 검증

```bash
uv run --frozen pytest -q labs/66_deferred
uv run --frozen python labs/66_deferred/deferred_demo.py --replay --check
uv run --frozen ruff check labs/66_deferred
uv run --frozen ruff format --check labs/66_deferred
```

완성 기준은 환경 35개, 제공한 계약 89개, 직접 쓴 테스트 2개를 합한 126개 통과와 재생 불일치 0건이다. 아래 값은 사전에 정한 기대값이다.

| 입력 | 기본 사례 | 대조 사례 |
| --- | --- | --- |
| 0.5B | 14건 중 유지 12, 확정 2 | 24건 중 대기 2, 검토 22 |
| 1.5B | 140건 중 유지 120, 확정 20 | 240건 중 대기 20, 검토 220 |

기본 132건 유지에는 이전 확정 44건과 검토 88건이 포함된다. 대조 사례는 시간 초과 22건을 12개 조건으로 변형한 것이므로 별도 집계한다. 대조 사례에서 확정이 발생하면 실패다. 채점용 조건명이나 정답표를 제출 함수에서 참조하지 않는다.

선택 사항으로 Docker가 있으면 `uv run --frozen python labs/66_deferred/deferred_demo.py --postgres --replay --check`로 일회용 PostgreSQL 17에서 재생할 수 있다. 준비 단계에서 실습 65의 접수를 재현한 후 재확인 조회만 읽기 전용으로 수행한다. 시각과 장애는 실험에서 주입한다.
