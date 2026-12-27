# 실습 74 · 조건부 종결과 응답 유실 복구

3번 완료 보고와 주문 원장이 일치했다. 종결 버튼을 누르기 직전에 다른 작업자가 4번 보류를 등록했다. 3번을 근거로 사건을 닫아도 될까?

실습 73은 누락 보고를 조회할 때의 변경을 찾았다. 이번에는 **조회가 끝난 뒤 종결을 저장할 때까지** 생긴 변경을 다룬다. 저장에 성공하고 응답만 사라진 경우도 있다. 이때는 다시 쓰지 않고 한 번만 읽어 확인한다.

## 시작

저장소 루트에서 실행한다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/74_finalize/test_finalize_setup.py
uv run --frozen python labs/74_finalize/finalize_demo.py
```

환경 검사 22개가 통과한다. 미리보기는 정해 둔 순서로 합성 DB를 조작해 실제 저장 횟수와 최종 종결 표시를 보여 준다. 제출한 함수가 없어도 실행된다. 기본은 SQLite 메모리 DB다. Docker가 있다면 명령 끝에 `--postgres`를 붙여 일회용 PostgreSQL 17을 사용해도 된다.

[제출한 두 함수](../../src/rule_replay/experiments/handoff_finalize.py)와 [직접 작성한 회귀 테스트](test_finalize_custom.py)를 통합했다. [실습 모듈](finalize.py)은 동일한 함수를 다시 내보낸다. 아래에 실습 요구사항을 보존한다. [자료형과 검증 함수](../../src/rule_replay/experiments/handoff_finalize_inputs.py), [실습 73](../../src/rule_replay/experiments/handoff_backfill.py), [계약 테스트](test_finalize_contract.py)를 참고한다. DB에 직접 접근하거나 실험 조건 이름과 정답표를 사용하지 않는다.

## 1. 종결 응답 확인

`verify_receipt(guard: Guard, receipt: Receipt | None) -> Finding`

- `Guard(ticket, through, binding, owner, revision)`은 이번 종결에 필요한 이관표, 마지막 보고 순번, 주문 식별자, 접수 키, **접수 후** 원장 버전이다.
- `Receipt(latest, through, proof, closed_at)`은 관찰한 최신 보고 `Notice`, 마지막 순번, 원장 근거 `Proof`, 저장된 종결 순번이다. **closed_at은 시각이 아니다.** 3은 3번 보고를 근거로 종결했다는 뜻이다. 이후 4번 보류가 도착해도 이전 값이 남을 수 있다.
- `receipt is None`은 상태를 확인할 수 없는 경우다. 유효한 응답 안의 `closed_at is None`은 종결 표시가 없음을 확인한 경우다.
- 먼저 `validate_guard(guard)`와 `validate_receipt(receipt)`를 호출한다. 형식 오류는 `ValueError`다. 두 입력을 변경하거나 외부 호출을 하지 않는다.

아래에서 **처음 해당하는 행**의 두 문자열을 `Finding(status, reason)`으로 반환한다.

| 순위 | 조건 | status | reason |
| ---: | --- | --- | --- |
| 1 | 응답이 None | unknown | unavailable |
| 2 | latest.ticket.incident가 요청한 사건과 다름 | disputed | wrong_ticket |
| 3 | 사건은 같지만 이관표의 다른 항목이 다름 | disputed | stale |
| 4 | through가 요청 순번과 다름. 감소한 경우도 포함 | unknown | source_changed |
| 5 | 같은 순번에 최신 동작이 hold | disputed | conflict |
| 6 | proof.source가 primary가 아님 | disputed | not_primary |
| 7 | proof.binding이 다름 | disputed | wrong_order |
| 8 | proof.state가 없거나 owner 또는 revision이 다름 | disputed | ledger_changed |
| 9 | closed_at이 None | pending | open |
| 10 | closed_at이 요청한 순번과 다름 | disputed | stale_marker |
| 11 | 위 검사를 모두 통과 | resolved | closed |

다른 작업자가 같은 조건으로 먼저 종결했어도 최종 상태가 맞으면 해결이다. 자신이 직접 저장한 건수와 구분한다.

## 2. 조건부 종결은 한 번만 요청

`finalize_once(history, limit, fetch, read, close, lookup) -> Finding`

1. 실습 73의 `validate_request(history, limit)`로 입력을 검사한다. 네 콜백이 모두 호출 가능한지 먼저 확인한다. 사용하지 않을 콜백까지 포함해 잘못된 입력은 호출 전 `ValueError`다.
2. 실습 73의 `restore_gap(history, limit, fetch, read)`를 한 번 실행한다. 결과가 `Finding("resolved", "matched")`와 다르면 그대로 반환한다. 추가 조회와 종결 요청은 없다.
3. 위 결과가 일치할 때만 아래 표의 조건으로 `close(guard)`를 한 번 호출한다. `read()`를 다시 호출하지 않는다. 정상 반환값은 None을 포함해 첫 함수로 검증한다.
4. **close 호출 자체가** `TimeoutError`를 낸 경우에만 `lookup(history.event.incident)`를 한 번 호출한다. 같은 조건으로 첫 함수를 사용해 반환값을 검증한다. 어떤 경우에도 두 번째 종결을 시도하지 않는다.

| Guard 필드 | 입력값 |
| --- | --- |
| ticket | `ticket_for(history.event)` |
| through | `history.through` |
| binding | `history.event.intent.binding` |
| owner | `history.event.intent.key` |
| revision | `history.event.intent.revision + 1` |

| 예외 발생 지점 | 처리 |
| --- | --- |
| 실습 73 내부 fetch, read | 실습 73 결과와 예외 처리 유지 |
| close의 BlockingIOError | 쓰기 전 잠금이므로 `pending / close_locked`, 재조회 없음 |
| close의 TimeoutError | 커밋 여부가 불분명해 위 4번 수행 |
| lookup의 TimeoutError | `unknown / lookup_timeout` |
| lookup의 BlockingIOError | `unknown / lookup_locked` |
| 잘못된 응답 또는 그 밖의 예외 | 호출자에게 그대로 전달 |

필요한 도구는 아래 모듈에서 가져올 수 있다.

```python
from rule_replay.experiments.handoff_backfill import restore_gap
from rule_replay.experiments.handoff_backfill_inputs import validate_request
from rule_replay.experiments.handoff_finalize_inputs import validate_guard, validate_receipt
from rule_replay.experiments.handoff_inputs import ticket_for
```

## 3. 작은 입력 예시

```python
from rule_replay.experiments.handoff_backfill_inputs import Patch
from rule_replay.experiments.handoff_closure_inputs import History, Update
from rule_replay.experiments.handoff_finalize_inputs import Guard, Receipt
from rule_replay.experiments.handoff_inputs import Notice, ticket_for
from rule_replay.experiments.handoff_trial import example
from rule_replay.experiments.reconcile_trial import snapshot
from rule_replay.experiments.triage_inputs import Proof

event = example()
item = event.intent
ticket = ticket_for(event)
done = Notice(ticket, "recorded")
hold = Notice(ticket, "hold")
history = History(event, 3, (Update(3, done), Update(1, hold)))
patch = Patch(3, (Update(2, hold),))
proof = Proof(item.binding, "primary", snapshot(item, "commit"))
guard = Guard(ticket, 3, item.binding, item.key, item.revision + 1)
```

한도 1에서 `fetch(event.incident, (2,))`는 patch를, `read()`는 proof를 반환한다. 이후 `close(guard)`가 다음과 같이 응답한다.

| close | lookup | 기대 판정 |
| --- | --- | --- |
| `Receipt(done, 3, proof, 3)` | 호출 없음 | resolved / closed |
| `Receipt(hold, 4, proof, None)` | 호출 없음 | unknown / source_changed |
| TimeoutError | `Receipt(done, 3, proof, None)` | pending / open |
| TimeoutError | `Receipt(hold, 4, proof, 3)` | unknown / source_changed |
| None | 호출 없음 | unknown / unavailable |

## 4. 직접 작성할 회귀 테스트

각 테스트에서 직접 입력과 모의 콜백을 만들어 `finalize_once`를 호출한다. 판정과 호출 인자, 순서, 횟수를 함께 검사한다. `unittest.mock.Mock`과 `mock_calls`를 사용해도 된다.

- 원장을 확인한 뒤 4번 보류가 도착한다. 종결 요청은 한 번이며 저장되지 않는다. 재조회가 없어야 한다.
- 커밋 후 응답을 잃는다. 한 번 재조회했을 때 종결 순번은 3이지만 최신 보류는 4다. 이전 종결을 인정하거나 다시 저장하면 안 된다.

## 5. 작성 후 검증

```bash
uv run --frozen pytest -q labs/74_finalize
uv run --frozen python labs/74_finalize/finalize_demo.py --check
uv run --frozen ruff check labs/74_finalize
uv run --frozen ruff format --check labs/74_finalize
```

기본 CI는 환경 22개, 계약 76개, 직접 작성한 2개로 총 100개를 실행한다. `--check`는 작성한 함수로 실제 조건부 SQL을 실행하고 호출 순서, 최종 저장 상태, 판정, 합성 배포 심사를 대조한다.

## 관측 범위

실습 73의 기본 이관 77건은 그대로 둔다. 별도의 일곱 대조에서 매번 같은 11건에만 변경을 가한다. 나머지 66건은 보고 없이 대기한다.

| 대조 | 재현한 상황 |
| --- | --- |
| steady | 원본과 원장 유지 |
| reopened | 저장 직전 4번 보류 추가 |
| revised | 저장 직전 같은 접수 키의 원장 버전 증가 |
| peer | 다른 작업자가 먼저 동일한 조건으로 종결 |
| lost_commit | 커밋 후 응답 유실 |
| lost_rollback | 롤백 후 응답 유실 |
| lost_reopen | 커밋 후 응답 유실, 재조회 전에 4번 보류 추가 |

[실험 저장소](../../src/rule_replay/experiments/handoff_finalize_store.py)는 세 연결로 변경 순서를 고정한다. 실습 73에서 얻은 보고와 원장 근거를 한 행에 담고 한 SQL 문으로 조건을 확인하며 종결 순번만 저장한다. 각 대조의 종결 표시는 DB에서 따로 읽어 확인한다. 실험용 한 행에서의 조건부 저장을 검증하며, 독립된 두 외부 시스템의 분산 트랜잭션이나 조회 이후의 상태를 보장하지 않는다. 실제 주문 변경, 외부 API 호출, 운영 배포 승인은 없다.
