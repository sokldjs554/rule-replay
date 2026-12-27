# 실습 73 · 누락된 이관 보고 복원

실습 72에서 원본의 마지막 순번은 3이었다. 도착한 보고는 3번 완료와 1번 보류뿐이었다. 2번을 다시 받았을 때 원본에 이미 4번 보류가 생겼다면, 3번 완료를 근거로 사건을 닫을 수 있을까?

이번에는 누락된 순번만 한 번에 요청한다. 같은 조회 시점에 확인한 원본의 마지막 순번이 바뀌었다면 기존 판정을 확정하지 않는다. 주문 원장에 접수가 저장됐어도 이 원칙을 지킨다.

## 시작

저장소 루트에서 실행한다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/73_backfill/test_backfill_setup.py
uv run --frozen python labs/73_backfill/backfill_demo.py
```

환경 검사 24개가 통과해야 한다. 미리보기는 제출 함수 없이 입력만 보여 준다. 기본은 SQLite 메모리 DB다. Docker를 쓰는 경우 미리보기 명령 끝에 `--postgres`를 붙이면 일회용 PostgreSQL 17에서 같은 관측을 수집한다.

[제출한 두 함수](../../src/rule_replay/experiments/handoff_backfill.py)와 [직접 작성한 테스트](test_backfill_custom.py)를 통합했다. [실습 파일](backfill.py)은 같은 함수를 다시 내보낸다. 아래는 실습 요구사항이다. 기존 [자료형](../../src/rule_replay/experiments/handoff_closure_inputs.py), [검증 도구](../../src/rule_replay/experiments/handoff_backfill_inputs.py), [실습 72 판정 함수](../../src/rule_replay/experiments/handoff_closure.py)를 사용한다. 실험용 정답표, 시나리오 이름, DB에 직접 접근하지 않는다.

## 1. 누락 순번 계산

`missing_sequences(history: History, limit: int) -> tuple[int, ...] | None`

- 두 함수 모두 먼저 `validate_request(history, limit)`로 형식을 확인한다. 한도는 0~32의 정수다. 불리언을 포함한 형식 오류는 `ValueError`다.
- `history.through`는 원본에서 확인한 마지막 순번이다. `history.updates`는 수신 순서대로 저장된 보고다. 이 함수는 순번의 존재 여부만 다룬다. 내용이 달라도 동일한 순번은 한 번만 센다.
- 마지막 순번이 `None`이거나 이를 넘는 보고가 있으면 `None`이다. 그 외에는 1부터 마지막 순번까지 빠진 번호를 오름차순 튜플로 반환한다. 모두 있으면 `()`다.
- 누락 수가 한도보다 크면 일부만 반환하지 않고 `None`을 반환한다. 한도와 같으면 모두 반환한다. 한도는 요청할 순번 수다.
- **전체 구간을 먼저 만들거나 순회하지 않는다.** 마지막 순번이 10¹²인 계약 테스트가 있다. 시간과 메모리는 수신 건수와 한도를 기준으로 제한한다.

| 마지막 순번 | 수신 순번 | 한도 | 반환 |
| ---: | --- | ---: | --- |
| 0 | 없음 | 0 | `()` |
| 3 | 3, 1, 3 | 1 | `(2,)` |
| 6 | 5, 2, 4, 5 | 3 | `(1, 3, 6)` |
| 6 | 5, 2, 4, 5 | 2 | `None` |

## 2. 한 번만 복원하고 다시 검증

`restore_gap(history: History, limit: int, fetch: Fetch, read: Read) -> Finding`

입력 검증 후 `fetch`와 `read`가 모두 호출 가능한지 검사한다. 어느 하나라도 아니면 조회 전에 `ValueError`다. 다음 순서대로 판정한다.

1. 실습 72의 `resolve_history(history, read)`를 사용한다. 결과가 `Finding("unknown", "gap")`이 아니면 그 결과를 그대로 반환한다. 이미 온전한 완료 보고는 기존 원장 검사를 받는다. 충돌, 다른 사건, 확정되지 않은 마지막 순번은 보완하지 않는다.
2. 누락일 때만 첫 함수를 사용한다. 한도 초과는 `Finding("unknown", "budget")`으로 끝낸다. 원본과 원장 모두 조회하지 않는다.
3. `fetch(history.event.incident, 누락_순번_튜플)`을 정확히 한 번 호출한다. 사건 번호와 순번 외의 주문 정보는 넘기지 않는다. 이 호출에서 발생한 `TimeoutError`는 `unknown / fetch_timeout`, `BlockingIOError`는 `unknown / fetch_locked`다. 다른 예외는 전파한다.
4. 응답 `Patch(through, updates)`에 `validate_patch(history, patch)`를 적용한다. 형식 오류는 `ValueError`다. 원본의 마지막 순번이 이전과 다르거나 `None`이면 `unknown / source_changed`다. 그다음 요청하지 않은 번호가 하나라도 있으면 `disputed / unexpected`다. 두 경우 모두 원장을 읽지 않는다.
5. 기존 보고 뒤에 응답 보고를 모두 붙인 새 `History`로 실습 72 판정을 다시 실행한다. 원본 입력은 변경하지 않는다. 응답의 마지막 원소가 최신이라는 보장은 없다. 빈 응답이나 부분 응답도 이 절차를 따른다. 누락이 남으면 `unknown / gap`이고, 같은 번호의 보고가 충돌하면 `disputed / conflict`다. 다른 사건이나 오래된 이관표 판정도 실습 72와 같다.

원본 재요청, 원장 쓰기, 접수 재시도는 없다. 원장 조회는 전체 과정에서 최대 한 번이다. 원장 시간 초과는 실습 68의 `pending / timeout`으로 유지한다. 원본 조회 시간 초과와 구분한다.

### 작은 예시

```python
from rule_replay.experiments.handoff_backfill_inputs import Patch
from rule_replay.experiments.handoff_closure_inputs import History, Update
from rule_replay.experiments.handoff_inputs import Notice, ticket_for
from rule_replay.experiments.handoff_trial import example
from rule_replay.experiments.reconcile_trial import snapshot
from rule_replay.experiments.triage_inputs import Proof

event = example()
ticket = ticket_for(event)
first = Update(1, Notice(ticket, "hold"))
middle = Update(2, Notice(ticket, "hold"))
last = Update(3, Notice(ticket, "recorded"))
history = History(event, 3, (last, first))
proof = Proof(event.intent.binding, "primary", snapshot(event.intent, "commit"))
```

위 이력에 한도 1을 적용한다. 원본 조회 인자는 `(event.incident, (2,))`다. `read()`는 호출되는 경우에만 `proof`를 반환한다.

| 원본 응답 | 기대 판정 | 원장 조회 |
| --- | --- | ---: |
| `Patch(3, (middle,))` | `resolved / matched` | 1회 |
| `Patch(4, (middle,))` | `unknown / source_changed` | 0회 |
| `Patch(3, ())` | `unknown / gap` | 0회 |
| `Patch(3, (middle, last))` | `disputed / unexpected` | 0회 |

## 3. 직접 작성할 회귀 테스트

- 2번을 요청한 사이 마지막 순번이 3에서 4로 바뀐다. 원본 요청 인자와 횟수, 판정, 원장 조회 0회를 확인한다.
- 마지막 순번이 2이고 1번 완료만 두 번 도착했다. 2번 보류를 복원했을 때 `pending / hold`인지, 원본 요청이 한 번이고 원장 조회가 없는지 확인한다.

각 테스트는 직접 구성한 입력으로 제출 함수를 호출한다. `unittest.mock.Mock`을 사용해도 된다.

## 4. 작성 후 실행

```bash
uv run --frozen pytest -q labs/73_backfill
uv run --frozen python labs/73_backfill/backfill_demo.py --check
uv run --frozen ruff check labs/73_backfill
uv run --frozen ruff format --check labs/73_backfill
```

[계약 검사](test_backfill_contract.py) 64개, 환경 검사 24개, 직접 작성한 테스트 2개로 총 90개다. 통합 후 기본 CI에 90개 모두 포함된다.

미리보기의 기본 이관 77건과 다섯 대조 조건은 같은 사건을 재사용한다. 각 대조에서 11건에만 누락을 넣었다. `stable`은 원본 유지, `moved`는 4번 보류 추가, `missing`은 보관소에도 2번 없음, `hold`는 마지막 보류 누락, `empty`는 주문 원장에 접수 없음이다. `--check`는 DB에서 미리 수집한 응답으로 호출 인자와 순서, 판정, 합성 배포 심사를 확인한다. 두 DB 간의 원자성이나 조회 후 추가 변경까지 보장하지 않는다. 실제 담당자에게 요청을 보내지 않는다.
