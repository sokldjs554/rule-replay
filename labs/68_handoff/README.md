# 실습 68 · 중복 이관 방지와 완료 보고 검증

이관표를 저장했지만 응답을 받지 못했다. 같은 요청이 다시 도착하면 원본을 보존해야 한다. 나중에 담당자가 접수 완료를 보고해도 다른 주문이나 오래된 이관표의 근거로 사건을 닫으면 안 된다.

실습 67의 기본 154건 중 이미 확정한 77건을 제외하고 **담당자 이관 77건**만 재생한다. 실제 담당자에게 보내지 않는다. 한 주문의 서로 다른 실행은 각각 독립된 사건이다.

## 시작

저장소 루트에서 실행한다. 기본 환경은 메모리 SQLite 대기열과 오프라인 주문 원장을 사용한다. Docker와 외부 API 키가 필요 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/68_handoff/test_handoff_setup.py
uv run --frozen python labs/68_handoff/handoff_demo.py --replay
```

환경 검사 37개가 통과한다. `--check`가 없으면 고정 입력과 저장소만 확인한다. 이때 출력되는 조회 횟수는 제출 함수가 결정한 값이 아니다. 제출 함수까지 재현하려면 아래의 `--check` 명령을 실행한다.

[제출 함수](../../src/rule_replay/experiments/handoff.py)를 패키지에 통합했다. [실습 모듈](handoff.py)과 API가 같은 구현을 사용하며 [직접 작성한 테스트](test_handoff_custom.py)를 CI에 포함했다.

| 모듈 | 제공 항목 |
| --- | --- |
| [handoff_inputs](../../src/rule_replay/experiments/handoff_inputs.py) | Event, Ticket, Stored, Notice, Resolution, ticket_for, validate_stored, validate_notice |
| [handoff_queue](../../src/rule_replay/experiments/handoff_queue.py) | temporary_queue, Queue.put, Queue.get, Queue.tickets |
| [handoff_trial](../../src/rule_replay/experiments/handoff_trial.py) | example() |
| [triage_inputs](../../src/rule_replay/experiments/triage_inputs.py) | Read, Proof, validate_proof |
| [preflight_inputs](../../src/rule_replay/experiments/preflight_inputs.py) | Route |
| [reservation_inputs](../../src/rule_replay/experiments/reservation_inputs.py) | State |

모듈 경로는 모두 `rule_replay.experiments` 아래다. 판단 함수는 전달받은 객체와 콜백만 사용한다. 채점용 정답표, 별도 원장 연결, 시나리오 이름은 입력에서 제외한다.

## 1. 이관표 전달

`submit_handoff(event: Event, put: Put) -> Delivery`

이벤트마다 상위 시스템에서 발급한 `incident`가 있다. 같은 사건을 재전달할 때는 이 값이 유지된다. 다른 사건에 같은 주문이 포함될 수 있으므로 주문이나 접수 키만으로 중복을 판정하지 않는다.

`ticket_for(event)`는 입력을 검증하고 사건 번호, 사유, 사용한 재시도 횟수, 증거 요약값을 담은 불변 이관표를 만든다. 주문과 키의 원문은 대기열에 넣지 않는다. 요약값은 내용 비교용이며 담당자의 신원을 증명하지 않는다.

이벤트가 잘못됐거나 `put`이 호출 가능하지 않으면 전달 전 `ValueError`다. 정상 입력에는 `put(ticket)`을 정확히 한 번 호출한다. 대기열은 사건 번호에 유일성 제약을 두고 최초 이관표를 보존한다. 저장 응답은 `Stored(created, ticket)`이다.

| 상황 | 반환할 문자열 |
| --- | --- |
| 호출 중 TimeoutError 또는 BlockingIOError | `"unknown"` |
| 저장된 이관표가 보낸 이관표와 어느 한 필드라도 다름 | `"conflict"` |
| 두 이관표가 같고 created가 True | `"created"` |
| 두 이관표가 같고 created가 False | `"duplicate"` |

응답을 비교하기 전에 `validate_stored`로 검증한다. 형식 오류는 `ValueError`로 전파한다. 같은 사건에서 증거만 달라져도 충돌이다. 응답이 끊겨도 함수 안에서는 재시도하지 않는다. 다음 전달은 호출자가 새로 시작한다.

```bash
uv run --frozen pytest -q labs/68_handoff/test_handoff_contract.py -k test_submit
```

첫 함수만으로 36개를 검사할 수 있다.

## 2. 담당자 완료 보고 검증

`audit_resolution(event: Event, notice: Notice | None, read: Read) -> Resolution`

`ticket_for(event)`와 `validate_notice(notice)`로 입력을 검증한다. `read`는 조회하지 않는 상황에도 호출 가능해야 한다. 입력 오류는 조회 전 `ValueError`다. 유효한 입력은 아래 표의 위에서부터 처음 해당하는 결과를 선택한다.

| 조회하지 않는 경우 | 반환값 |
| --- | --- |
| 담당자 응답이 없음 · notice가 None | `Resolution("pending", "waiting")` |
| 응답의 이관표가 다른 사건 번호를 가리킴 | `Resolution("disputed", "wrong_ticket")` |
| 같은 사건이지만 이관표 내용이 하나라도 다름 | `Resolution("disputed", "stale")` |
| 이관표가 일치하고 담당자가 hold로 보류 | `Resolution("pending", "hold")` |
| recorded 보고지만 event.reason이 unverified이거나 event.intent.route가 `Route("승인", "verified")`와 다름 | `Resolution("disputed", "unverified")` |

남은 경우는 이관표가 일치하고 승인 근거가 있는 `recorded` 보고다. 인자 없이 `read()`를 한 번만 호출한다. 조회 시간 초과는 `Resolution("pending", "timeout")`, 잠금은 `Resolution("pending", "locked")`다. 장애 예외는 각각 `TimeoutError`, `BlockingIOError`다. 두 함수 모두 명시된 예외 이외에는 그대로 전파한다.

`validate_proof(proof)`로 원장 응답 형식을 먼저 검사한다. 응답 자체가 None이면 형식 오류다. 주문 없음은 유효한 응답의 state가 None인 경우다.

| 유효한 응답의 검사 순서 | 반환값 |
| --- | --- |
| 1. 출처가 replica | `Resolution("disputed", "not_primary")` |
| 2. 주문 binding 불일치 | `Resolution("disputed", "wrong_order")` |
| 3. state 없음 | `Resolution("disputed", "missing")` |
| 4. 소유자가 존재하고 요청 키와 다름 | `Resolution("disputed", "occupied")` |
| 5. 소유자가 없고 버전이 원래와 같음 | `Resolution("disputed", "empty")` |
| 6. 소유자가 없고 버전이 달라졌거나, 같은 키지만 버전이 정확히 한 단계 증가하지 않음 | `Resolution("disputed", "changed")` |
| 7. 기준 원장에서 같은 주문, 같은 키, 원래 버전 + 1 확인 | `Resolution("resolved", "matched")` |

이 검사는 접수 사실만 판정한다. 주문을 변경하거나 재접수하지 않는다.

### 입력과 출력 예시

`event = example()`은 원래 주문 버전 7, 승인 검증 완료, 사유 exhausted, 이전 재시도 1회다. `ticket = ticket_for(event)`를 사용한다.

| 입력 | 기대 결과 |
| --- | --- |
| 빈 대기열에 event 전달, 이후 동일한 event를 별도 호출로 재전달 | 첫 호출 created, 다음 호출 duplicate, 이관표 1개 |
| 같은 incident에 다른 접수 키를 가진 event 전달 | conflict, 원본 이관표 유지 |
| `Notice(ticket, "recorded")`와 `Proof(event.intent.binding, "primary", State(8, event.intent.key))` | resolved / matched |
| 같은 보고에 `State(7, None)` 관측 | disputed / empty |
| 같은 보고에서 조회 응답 유실 | pending / timeout |

## 3. 직접 작성한 회귀 테스트

- `test_retry_after_lost_ack_preserves_original_ticket`에서 `with temporary_queue() as queue`를 사용한다. 첫 콜백은 `queue.put`으로 저장한 직후 `TimeoutError`를 발생시킨다. 다음 호출에는 정상 콜백을 전달한다. 순서대로 unknown, duplicate가 반환되고, 큐 호출은 총 2회이며 원본 한 건만 남았는지 확인한다. `queue.puts`와 `queue.tickets()`를 쓸 수 있다.
- `test_hold_with_stale_evidence_is_disputed_without_read`에서 같은 사건의 evidence만 다른 유효한 64자리 소문자 16진 문자열로 바꾼다. hold 보고라도 disputed / stale이고 콜백 호출이 없는지 검사한다.

## 통합 결과 재현

```bash
uv run --frozen pytest -q labs/68_handoff
uv run --frozen python labs/68_handoff/handoff_demo.py --replay --check
uv run --frozen ruff check labs/68_handoff
uv run --frozen ruff format --check labs/68_handoff
```

환경 검사 37개, 계약 테스트 100개, 직접 작성한 테스트 2개가 **모두 통과**했다. [이관 검증 화면](https://rule-replay-showcase.ykh13571.chatgpt.site/#handoff)에서 모의 보고와 기준 원장을 비교할 수 있다.

| 고정 입력 출처 | 전달 기대값 | 기본 기대값 | 모의 대조 기대값 |
| --- | --- | --- | --- |
| 0.5B | 최초·중복·충돌 각 7건 | 대기 7건 | 완료 1, 대기 3, 불일치 13 |
| 1.5B | 최초·중복·충돌 각 70건 | 대기 70건 | 완료 10, 대기 30, 불일치 130 |

실제 담당자 답변은 수집하지 않았다. 기본 77건을 완료로 바꾸면 실패다. 별도 대조 187건은 원장을 그대로 두고 완료 보고를 넣은 77건과 재시도를 소진한 11건에 조건을 10개씩 적용한 110건이다. 대조 결과를 실습 67의 확정 건수에 더하지 않는다.

Docker가 있으면 `uv run --frozen python labs/68_handoff/handoff_demo.py --postgres --replay --check`로 일회용 PostgreSQL 17에서 검증할 수 있다. 종료 시 이관표와 주문 원장을 폐기한다.
