# 실습 78 · 응답이 끊긴 5% 전환을 누가 저장했을까?

실습 77에서 전환 직후 응답을 잃은 작업자는 `unknown`을 반환했다. 이후 5%가 보여도 다른 작업자가 먼저 저장했을 수 있다. 반대로 현재 0%여도 내 요청이 저장된 뒤 복구됐을 수 있다. 이번에는 **처음 요청한 개정 번호의 저장 주체**와 **해당 개정이 아직 최신인지**를 판별한다.

## 시작하기

저장소 루트에서 실행한다. 기본 환경은 SQLite다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/78_attribution/test_attribution_setup.py
uv run --frozen python labs/78_attribution/attribution_demo.py
```

환경 검사 12개와 미리보기 18개 조건을 실행한다. [attribution.py](attribution.py)는 [제출한 서비스 구현](../../src/rule_replay/experiments/handoff_attribution.py)을 가져온다. [직접 작성한 테스트](test_attribution_custom.py)도 기본 CI에 포함한다. DB 연결, 전환 재요청, 새 승인 발급은 필요 없다. 함수는 조건 이름과 실행기 정답표에 접근하지 않는다.

## 입력과 예시

[타입과 검증 도구](../../src/rule_replay/experiments/handoff_attribution_inputs.py) 및 [실습 77의 Change와 Route](../../src/rule_replay/experiments/handoff_promotion_inputs.py)를 사용한다.

- `Ticket(operation, change)`는 응답을 잃은 최초 요청이다. 작업 시도별로 operation이 다르다. 두 작업자가 같은 Change를 보낼 수 있다.
- `change.expected`는 요청 직전 상태다. Route의 필드는 bundle, generation, revision, percent 순서다. 같은 배포 대상은 bundle과 generation이 모두 같다. revision은 저장할 때마다 증가한다.
- `Receipt(operation, binding, applied)`는 최초 요청이 노린 개정 번호에 실제로 저장된 전환 기록이다. applied는 저장 직후의 Route다. `binding(change)`는 요청 전 상태, 승인, 검사 시각에 의존한다. operation은 포함하지 않는다.
- `Snapshot(source, current, receipt)`은 별도 연결에서 현재 경로와 **최초 요청이 노린 개정의 기록**을 한 SQL 문으로 읽은 결과다. 이후 변경이 있어도 최신 전환 기록으로 바꾸지 않는다. receipt가 None일 수 있다.
- `Attribution(writer, reason)`이 반환값이다. `self`는 내 요청 ID로 저장, `peer`는 다른 요청 ID로 저장, `unknown`은 근거 부족, `disputed`는 기록 모순이다. 실제 사람의 신원을 식별하지 않는다.

```python
from dataclasses import replace
from rule_replay.experiments.handoff_attribution_trial import example

ticket, view = example()
# 요청 전 0% · 개정 1, 전환 기록 5% · 개정 2, 현재 5% · 개정 2
later = replace(view, current=replace(view.current, revision=3, percent=0))
```

| 호출 | 기대 결과 |
| --- | --- |
| `attribute(ticket, view)` | `Attribution("self", "current")` |
| `attribute(ticket, later)` | `Attribution("self", "superseded")` |
| `attribute(ticket, replace(view, receipt=None))` | `Attribution("unknown", "gap")` |
| `resolve_once(ticket, lambda _: None)` | `Attribution("unknown", "missing")` |

## 1. attribute(ticket, view)

`validate_ticket`과 `validate_snapshot`을 먼저 실행한다. 형식 오류는 ValueError다. 복제본이라도 잘못된 형식을 무시하지 않는다. `view=None`은 이 함수에서 형식 오류다. 입력을 변경하지 않는다.

기준 상태를 B = ticket.change.expected, 목표 상태를 A = B와 같은 대상에서 revision만 1 증가하고 percent가 5인 Route로 정의한다. 개정 번호와 세대를 1로 가정하지 않는다. 아래 표는 위에서부터 우선한다.

| 조건 | writer | reason |
| --- | --- | --- |
| source가 replica | unknown | replica |
| current와 B의 배포 대상이 다름 | disputed | target |
| receipt가 없음 | 다음 표 사용 | |
| receipt.applied가 A와 한 필드라도 다름 | disputed | receipt |
| receipt.operation이 내 ID이고 receipt.binding이 `binding(ticket.change)`와 다름 | disputed | binding |
| current의 개정이 A보다 작거나, A와 개정이 같지만 비율이 다름 | disputed | state |
| current가 A와 같음 | 아래 주체 규칙 | current |
| current의 개정이 A보다 큼 | 아래 주체 규칙 | superseded |

마지막 두 행에서는 기록의 operation이 내 ID와 같으면 self, 다르면 peer다. peer의 승인 시각 등은 알 수 없으므로 내 binding과의 일치를 요구하지 않는다. 과거에 누가 저장했는지와 현재 경로의 소유자는 다를 수 있다. 이후 비율이 다시 5%가 돼도 개정 번호가 증가하면 superseded다.

**전환 기록이 없을 때**는 current와 B를 비교한다.

| 조건 | writer | reason |
| --- | --- | --- |
| current의 개정이 B보다 작음 | unknown | stale |
| current가 B와 같음 | unknown | unchanged |
| 개정은 B와 같고 비율이 다름 | disputed | state |
| current의 개정이 B보다 큼 | unknown | gap |

unchanged는 조회 시점에 이전 상태가 보인다는 뜻이다. 롤백을 확정하거나 재시도해도 된다는 뜻으로 사용하지 않는다.

## 2. resolve_once(ticket, lookup)

조회하기 전에 `validate_ticket`으로 요청을 검증하고 lookup이 호출 가능한지 확인한다. 유효하지 않으면 조회 없이 ValueError다. 원래 ticket 하나를 위치 인자로 전달해 정확히 한 번 조회한다.

| lookup의 결과 | 처리 |
| --- | --- |
| Snapshot | `attribute(ticket, view)` 결과 사용 |
| None | `Attribution("unknown", "missing")` |
| BlockingIOError | `Attribution("unknown", "locked")` |
| TimeoutError | `Attribution("unknown", "timeout")` |
| 그 밖의 예외 | 같은 예외를 그대로 전파 |
| 그 밖의 잘못된 반환값 | ValueError |

전환 요청의 응답 유실은 이미 발생했다. 여기서 TimeoutError는 그 뒤의 **조회**도 시간 초과된 경우다. 어떤 경우에도 재조회하거나 쓰지 않는다.

## 3. 직접 작성할 회귀 테스트

`example()`, `dataclasses.replace`, `unittest.mock.Mock`을 사용할 수 있다. 두 테스트 모두 `resolve_once`의 반환값과 원래 ticket으로 한 번만 조회했음을 확인한다. 실행기 정답표는 가져오지 않는다.

1. `test_peer_same_change_after_timeout` — 같은 Change와 같은 binding을 유지하고 전환 기록의 operation만 다른 유효한 값으로 바꾼다. 예를 들어 예시와 다른 소문자 16진수 64자리 문자열을 쓴다. 현재 상태는 개정 2, 5%다. 조회는 성공한다. 기대값은 `Attribution("peer", "current")`이다.
2. `test_return_to_five_is_not_current` — 내 전환 기록을 개정 2, 5%로 보존한다. 현재 상태만 개정 4, 5%로 바꾼다. 중간에 0%로 복구했다가 같은 비율로 돌아온 상황이다. 기대값은 `Attribution("self", "superseded")`이다.

## 4. 통합 결과 확인

```bash
uv run --frozen pytest -q labs/78_attribution
uv run --frozen python labs/78_attribution/attribution_demo.py --check
uv run --frozen ruff check labs/78_attribution
uv run --frozen ruff format --check labs/78_attribution
```

환경 12개, [계약 테스트](test_attribution_contract.py) 80개, 직접 작성한 테스트 2개로 **94개가 통과**했다. [검증 결과](../../docs/verification.md#attribution-78)에서 별도의 API 검사도 확인할 수 있다. Docker를 사용할 수 있으면 미리보기나 검증 명령에 `--postgres`를 추가해 일회용 PostgreSQL 17로 실행할 수 있다.

## 실험 범위

[실행기](../../src/rule_replay/experiments/handoff_attribution_trial.py)는 실습 77의 검증된 합성 대조 ready 하나에서 18개 상황을 재현한다. [저장소](../../src/rule_replay/experiments/handoff_attribution_store.py)는 조건부 UPDATE와 전환 기록 INSERT를 같은 트랜잭션에 둔다. legacy는 전환 기록을 남기지 않는 이전 저장 경로다. 경쟁 순서는 고정하며, 복제본 표시와 잘못된 응답, 조회 실패는 독립 조회 후 주입한다. 실제 복제 지연이나 네트워크 장애율을 측정하지 않는다. 운영 트래픽과 외부 주문은 변경하지 않는다.
