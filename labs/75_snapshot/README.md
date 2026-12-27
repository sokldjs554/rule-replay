# 실습 75 · 분리된 이관표와 주문 원장 대조

종결 표시가 있는 이관표를 읽었다. 잠시 후 주문 원장에서도 접수 키와 버전이 일치했다. 이 두 사실이 동시에 참이었던 순간이 있었을까?

| 순서 | 이관표 | 주문 원장 | 읽은 값 |
| --- | --- | --- | --- |
| 1 | 종결, 변경 번호 1 | 불일치 | 이관표 1 |
| 2 | 종결 취소, 변경 번호 2 | 일치 | 원장 1 |
| 3 | 다시 종결, 변경 번호 3 | 다시 불일치 | 이관표 2 |
| 4 | 종결, 변경 번호 3 | 불일치 | 원장 2 → 이관표 3 |

첫 두 조회만 합치면 실제로 존재한 적 없는 종결 근거가 된다. 1번과 3번에서 같은 종결 표시가 보이지만 중간에 사라졌다 돌아왔다. 이런 변화를 ABA 문제라고 한다. 이번에는 **읽기만으로** 이를 구분한다.

## 1. 시작하기

저장소 루트에서 실행한다. 기본 환경에는 Docker나 API 키가 필요 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/75_snapshot/test_snapshot_setup.py
uv run --frozen python labs/75_snapshot/snapshot_demo.py
```

[제출 구현](../../src/rule_replay/experiments/handoff_snapshot.py)을 패키지로 옮겨 [snapshot.py](snapshot.py)와 API가 함께 사용한다. 기본 CI는 환경 검사 14개, [계약 테스트](test_snapshot_contract.py) 71개와 [직접 작성한 회귀 테스트](test_snapshot_custom.py) 2개를 실행한다. [공개 데모](https://rule-replay-showcase.ykh13571.chatgpt.site/#handoff-snapshot)에서 조회 순서를 확인할 수 있다.

## 2. 입력 만들기

```python
from dataclasses import replace

from rule_replay.experiments.handoff_closure_inputs import Finding
from rule_replay.experiments.handoff_finalize_inputs import Guard
from rule_replay.experiments.handoff_inputs import Notice, ticket_for
from rule_replay.experiments.handoff_snapshot_inputs import Head
from rule_replay.experiments.handoff_trial import example
from rule_replay.experiments.reconcile_trial import snapshot as state
from rule_replay.experiments.triage_inputs import Proof

event = example()
item = event.intent
ticket = ticket_for(event)
guard = Guard(ticket, 3, item.binding, item.key, item.revision + 1)
closed = Head(1, Notice(ticket, "recorded"), 3, 3)
proof = Proof(item.binding, "primary", state(item, "commit"))
```

- `guard`는 실습 74에서 종결에 사용한 기준이다. 사건, 보고 순번, 주문, 접수 키, 원장 버전을 고정한다.
- `Head(stamp, latest, through, closed_at)`에서 `stamp`는 이관표가 바뀔 때마다 증가한다. `through`는 마지막 보고 순번이다. 종결 표시만 바뀌면 `stamp`만 증가할 수 있다. `closed_at`은 종결한 보고 순번이며 없으면 `None`이다.
- `Proof(binding, source, state)`는 원장의 응답이다. `state=None`은 조회에 성공했으나 행이 없다는 뜻이다. 콜백 자체가 `None`을 반환하는 경우와 구별한다.

## 3. judge_window(guard, before, proof, after) → Finding

원장을 한 번 읽은 앞뒤의 이관표를 비교한다. 외부 호출 없이 아래 표에서 처음 해당하는 행을 적용한다. 결과 표기는 `상태 / 사유`이며 반환형은 `Finding(status, reason)`이다.

| 우선순위 | 조건 | 결과 |
| --- | --- | --- |
| 1 | 네 입력 중 형식 오류 또는 None | ValueError |
| 2 | 어느 한쪽이라도 사건 ID가 기준과 다름 | disputed / wrong_ticket |
| 3 | 어느 한쪽이라도 전체 Ticket이 기준과 다름 | disputed / stale |
| 4 | 원장 출처가 primary가 아님 | disputed / not_primary |
| 5 | 주문 binding이 기준과 다름 | disputed / wrong_order |
| 6 | 앞에서 뒤로 stamp 또는 through가 감소 | disputed / rewind |
| 7 | stamp가 같은데 Head 내용이 다름 | disputed / inconsistent |
| 8 | stamp 증가. 원래 값으로 되돌아온 경우도 포함 | unknown / unstable |
| 9 | 동일한 Head 두 개 | 실습 74의 verify_receipt 결과 그대로 |

[validate_guard와 Receipt](../../src/rule_replay/experiments/handoff_finalize_inputs.py), [validate_head](../../src/rule_replay/experiments/handoff_snapshot_inputs.py), [validate_proof](../../src/rule_replay/experiments/triage_inputs.py)를 사용한다. 마지막 행에서는 뒤쪽 이관표의 latest, through, 이번 원장 응답, 뒤쪽 closed_at 순으로 Receipt를 구성한다. [verify_receipt](../../src/rule_replay/experiments/handoff_finalize.py)는 보고 순번, 보류, 원장 상태, 종결 표시를 차례로 검증한다.

| before | proof | after | 기대 결과 |
| --- | --- | --- | --- |
| closed | proof | closed | resolved / closed |
| closed | proof | replace(closed, stamp=3) | unknown / unstable |
| closed | proof | replace(closed, closed_at=None) | disputed / inconsistent |
| closed | replace(proof, state=None) | closed | disputed / ledger_changed |

## 4. audit_snapshot(guard, read_head, read_order) → Finding

- 첫 호출 전에 guard와 두 콜백의 호출 가능 여부를 검사한다. 잘못되면 ValueError를 발생시킨다.
- H는 `read_head(guard.ticket.incident)`, P는 `read_order(guard.binding)`이다. H1 → P1 → H2 순으로 읽고 각 응답 형식을 즉시 검사한다. 형식이 유효한 사건·주문 불일치 등은 세 응답을 모은 뒤 judge_window에서 판정한다.
- 첫 결과가 정확히 `Finding("unknown", "unstable")`일 때만 H2를 그대로 재사용하여 P2 → H3를 추가로 읽는다. H2, P2, H3로 판정한 결과를 그대로 반환한다. 두 번째도 불안정하면 거기서 끝낸다. 총 조회 상한은 5회다.
- 어느 위치에서든 아래 상황이 발생하면 즉시 중단한다. 추가 조회, 저장, 종결 요청은 없다.

| 콜백 결과 | 처리 |
| --- | --- |
| None | unknown / unavailable |
| TimeoutError | unknown / timeout |
| BlockingIOError | unknown / locked |
| 응답 형식 오류 | ValueError |
| 다른 예외 | 원래 예외 그대로 전파 |

## 5. 직접 작성할 회귀 테스트

공통 예시와 모의 콜백을 활용해 두 테스트를 작성한다. 각각 결과와 **두 콜백을 합친 호출 순서, 키, 총 횟수**를 검증한다. 예를 들어 하나의 `unittest.mock.Mock` 아래 head, order의 `side_effect`를 설정하면 부모의 `mock_calls`로 순서를 확인할 수 있다. 실험 실행기나 정답표를 호출하지 않는다.

1. `test_marker_returns_but_ledger_has_changed` — 위 도입 사례. H의 변경 번호는 1, 3, 3이고 종결 표시는 모두 3이다. P1은 일치하고 P2는 같은 접수 키에서 버전이 증가한다(`state(item, "old")`). 기대 결과는 `disputed / ledger_changed`, 총 5회다.
2. `test_second_window_still_moving` — 변경 번호는 1, 2, 3이며 종결 표시는 3, None, 3이다. 원장 두 번 모두 일치한다. 기대 결과는 `unknown / unstable`, 총 5회다.

## 6. 작성 후 검증

```bash
uv run --frozen pytest -q labs/75_snapshot
uv run --frozen python labs/75_snapshot/snapshot_demo.py --check
uv run --frozen ruff check labs/75_snapshot
uv run --frozen ruff format --check labs/75_snapshot
```

통합 시점에 87개가 통과했다. Docker가 있다면 `--check --layout pg-sqlite`도 실행할 수 있다. 구성은 이관표, 원장 순서이며 sqlite(기본), postgres, sqlite-pg, pg-sqlite 중 선택한다. PostgreSQL은 로컬 일회용 컨테이너를 쓴다.

[실행기](../../src/rule_replay/experiments/handoff_snapshot_trial.py)는 두 SQL 연결에서 변경과 조회 순서를 고정해 기록한다. `--check`는 그 응답을 콜백으로 재생해 키, 순서, 횟수, 판정, 합성 배포 심사를 대조한다. 기본 명단 77건은 그대로 두고 각 대조에서 동일한 11건만 검사한다. 66건은 대기하므로 모두 해결된 대조도 배포 승인으로 이어지지 않는다.

| 대조 | 대상 11건의 관측 결과 | 합성 심사 |
| --- | --- | --- |
| stable · 종결 유지 | resolved / closed | hold |
| open · 종결 표시 없음 | pending / open | hold |
| settled · 두 번째 구간에서 종결 유지 | resolved / closed | hold |
| skew · 새 보류 보고와 함께 종결 취소 | unknown / source_changed | hold |
| aba · 취소 후 복구되는 동안에만 원장 일치 | disputed / ledger_changed | block |
| busy · 두 구간에서 모두 이관표 변경 | unknown / unstable | block |
| stale · 새 보류 보고에 과거 종결 표시 잔존 | unknown / source_changed | block |

마지막 이관표에 종결 표시가 남아 있는데 해결 근거가 없으면 차단한다. 이 실험은 각 조회가 최신 커밋을 읽고 이관표의 모든 변경이 번호를 증가시키며 번호가 재사용되지 않는다고 가정한다. 관측 구간 안의 원장 조회 시점에만 해당하는 판정이다. 분산 트랜잭션, 조회 이후의 상태, 실제 운영 배포를 보장하지 않는다.
