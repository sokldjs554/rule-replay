# 실습 79 · 최초 작업자의 5% 카나리 조건부 복구

전환 응답이 끊긴 뒤 5% 경로에서 장애를 관측했다. 내 요청이 처음 저장한 5%가 아직 활성 상태라면 장애 기준에 따라 복구할 수 있다. 다른 작업자가 저장했거나 이미 경로가 바뀌었다면 담당자에게 넘긴다. 심사 뒤에 발생한 경합은 저장소가 마지막으로 검사한다.

## 1. 시작하기

저장소 루트에서 실행한다. 기본 환경은 SQLite다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/79_containment/test_containment_setup.py
uv run --frozen python labs/79_containment/containment_demo.py
```

환경 검사 17개 통과와 미리보기 36줄을 확인한다. 이번에 수정할 파일은 **labs/79_containment** 안의 [containment.py](containment.py)와 [test_containment_custom.py](test_containment_custom.py)다. 네 곳의 `NotImplementedError`를 채우고 필요한 import를 추가한다. 구현은 실행 조건 이름, 정답표, DB 연결 또는 실측 결과를 사용하지 않는다.

## 2. 입력과 예시

[입력 타입](../../src/rule_replay/experiments/handoff_containment_inputs.py), [실습 78 판정](../../src/rule_replay/experiments/handoff_attribution.py), [관제 기준](../../src/rule_replay/release/monitor.py), [경로 검증](../../src/rule_replay/experiments/handoff_promotion_inputs.py)을 사용한다.

- `Review(ticket, view, samples)`의 ticket은 실습 78의 최초 전환 요청이다. view는 그때 한 번 조회한 Snapshot이며 조회할 수 없었다면 None이다. samples는 도착한 순서대로 주어진 튜플이다.
- `Sample(operation, route, slot, critical, baseline, candidate)`는 한 전환에 대한 5분 구간이다. slot은 0부터 가능한 구간 번호다. 순서가 섞이거나 번호가 빠지거나 같은 구간이 여러 번 도착할 수 있다.
- `Stats(count, errors, p95_ns)`는 요청 수, 오류 수, 95백분위 지연 시간이다. baseline과 candidate는 각각 기존 버전과 후보 버전 통계이며 각각 None일 수 있다. critical은 통계와 독립적인 중대 장애 신호다.
- `Plan(action, reason, slot=None)`의 slot은 복구를 처음 촉발한 구간이다. 검토와 관측 유지에서는 항상 None이다.
- `Undo(ticket, expected)`의 expected는 조회에서 확인한 현재 5% 경로다. `Attempt(plan, outcome)`은 사전 판단과 이번 작업자가 확인한 요청 결과를 구분한다.

```python
from dataclasses import replace
from unittest.mock import Mock
from rule_replay.experiments.handoff_containment_trial import example

review = example()
# 현재 세대 1, 개정 2, 비율 5%. 관측은 구간 8, 7 순서로 도착했다.
restored = replace(review.view.current, generation=2, revision=3, percent=0)
callback = Mock(return_value=restored)
```

예시의 기준 오류율은 1%다. 구간 7의 후보 오류율은 4%이고 구간 8의 후보 지연은 기준 100에 대해 151이다. 두 값은 실습용 합성 입력이다.

| 호출 | 기대 반환값 |
| --- | --- |
| `assess_rollback(review)` | `Plan("restore", "degraded", 8)` |
| `assess_rollback(replace(review, samples=()))` | `Plan("watch", "gap")` |
| `assess_rollback(replace(review, view=None))` | `Plan("review", "unverified")` |
| `recover_once(review, callback)` | `Attempt(Plan("restore", "degraded", 8), "applied")` |

## 3. assess_rollback(review) → Plan

**입력 검증과 저장 주체.** 먼저 `validate_review`로 모든 입력을 확인한다. 잘못된 형식은 항상 ValueError다. view가 있으면 실습 78의 `attribute(ticket, view)`를 사용한다. 다음 표는 위에서부터 우선한다. 자동 복구 권한이 없는 중대 장애는 검토로 넘긴다.

| 조건 | 반환값 |
| --- | --- |
| view가 None이거나 writer가 unknown | `Plan("review", "unverified")` |
| writer가 disputed | `Plan("review", "disputed")` |
| reason이 superseded인 경우. peer도 포함 | `Plan("review", "superseded")` |
| writer가 peer이고 reason이 current | `Plan("review", "peer")` |
| writer가 self이고 reason이 current | 아래 관측 자료 검사 진행 |

**관측 자료 전체 검사.** 먼저 모든 행의 operation이 ticket.operation과 같은지, route 전체가 view.current와 같은지 확인한다. 하나라도 다르면 `Plan("review", "scope")`다. 다음으로 같은 slot에 내용이 다른 행이 있으면 `Plan("review", "duplicate")`다. 완전히 같은 행이 여러 번 도착하면 한 번으로 센다. 이 두 검사는 뒤쪽 행까지 적용하며 중대 장애 신호보다 우선한다.

**시간순 판정.** slot이 작은 순서로 실제 도착한 구간만 살펴본다. 번호가 매우 클 수 있다. 입력을 변경하지 않는다.

1. critical이 True면 통계가 없어도 그 구간에 `Plan("restore", "critical", slot)`이 성립한다.
2. 양쪽 통계가 모두 있을 때 `rule_replay.release.monitor.degraded(baseline, candidate)`로 악화 여부를 확인한다. 후보 오류율이 기존보다 **2%p 초과** 높거나 후보 지연이 기존의 **1.5배 초과**면 악화다. 정확히 경계에 있으면 해당 지표는 악화가 아니다.
3. 구간 번호가 1 차이인 두 구간이 모두 악화되면 두 번째 구간에 `Plan("restore", "degraded", slot)`이 성립한다. 두 구간의 악화 원인은 달라도 된다. 구간 누락, 통계 누락, 정상 관측은 연속성을 끊는다.
4. 가장 이른 복구 조건을 선택한다. 동일한 구간에 두 조건이 동시에 성립하면 critical이 우선한다. 이미 성립한 복구를 이후 정상 관측이나 공백으로 취소하지 않는다.
5. 복구 조건이 없고 관측이 비었거나 마지막 구간의 통계 한쪽 이상이 없으면 `Plan("watch", "gap")`이다. 나머지는 `Plan("watch", "observe")`다. 중간 구간이 빠져도 마지막 구간의 양쪽 통계가 있으면 마지막 상태는 observe다.

## 4. recover_once(review, restore) → Attempt

입력 오류와 호출할 수 없는 restore는 요청 전에 ValueError로 처리한다. 검토나 관측 유지에서도 마찬가지다. `assess_rollback`의 Plan을 결과에 그대로 보존한다.

- action이 review 또는 watch라면 restore를 호출하지 않고 outcome을 `"skipped"`로 반환한다.
- action이 restore라면 `Undo(review.ticket, review.view.current)` 하나를 위치 인자로 정확히 한 번 전달한다. 최초 전환 전의 0% 경로를 보내지 않는다. 추가 조회나 재시도는 없다.

| 응답 또는 예외 | 처리 |
| --- | --- |
| None | `"conflict"` |
| 같은 bundle, 현재 generation과 revision이 각각 정확히 1 증가, percent가 0인 Route | `"applied"` |
| 형식은 맞지만 성공 조건이 다른 Route | `"mismatch"` |
| 형식이 잘못된 응답 | `validate_route`의 ValueError |
| BlockingIOError | `"locked"` |
| TimeoutError | `"unknown"` |
| 그 밖의 예외 | 같은 예외를 그대로 전파 |

None은 저장 직전 조건 불일치다. 다른 작업자가 복구해 최종 비율이 0%여도 내 요청의 성공으로 판단하지 않는다. TimeoutError는 복구 커밋과 롤백 뒤에 모두 발생할 수 있다.

## 5. 직접 작성할 회귀 테스트

`example()`, `dataclasses.replace`, `Mock`을 사용해도 된다. 실행기 정답표는 가져오지 않는다.

1. `test_foreign_alarm_cannot_undo_current_route` — 예시의 두 관측을 유지하고 slot 9에 다른 operation의 중대 장애 행을 추가한다. operation은 원본과 다른 유효한 소문자 16진수 64자리 문자열이다. `recover_once`가 `Attempt(Plan("review", "scope"), "skipped")`를 반환하고 복구 요청이 0회인지 확인한다.
2. `test_reply_lost_after_restore` — 예시에서 모의 저장소를 세대 2, 개정 3, 비율 0%로 바꾼 직후 TimeoutError를 발생시킨다. `Attempt(Plan("restore", "degraded", 8), "unknown")`과 바뀐 저장 상태를 확인한다. 정확한 Undo로 한 번만 호출해야 한다.

## 6. 작성 후 검증

```bash
uv run --frozen pytest -q labs/79_containment
uv run --frozen python labs/79_containment/containment_demo.py --check
uv run --frozen ruff check labs/79_containment
uv run --frozen ruff format --check labs/79_containment
```

목표는 환경 17개, [계약 테스트](test_containment_contract.py) 108개, 직접 작성한 회귀 테스트 2개로 **127개 통과**다. 제출 전 기본 CI에는 환경 검사만 포함한다. Docker를 사용할 수 있으면 미리보기와 검증 명령에 `--postgres`를 추가해 일회용 PostgreSQL 17로 실행할 수 있다.

## 검증 범위

[실행기](../../src/rule_replay/experiments/handoff_containment_trial.py)는 실습 78의 18개 조건에 중대 장애 신호를 붙이고, 별도로 관측 12개와 저장 경합 및 응답 유실 6개를 재현한다. [복구 저장소](../../src/rule_replay/experiments/handoff_containment_store.py)는 한 SQL 문에서 활성 경로와 최초 전환 기록을 다시 대조한다. 복구 시 세대와 개정을 늘리고 비율을 0%로 바꾸며 기존 승인을 해제한다. 별도 연결로 최종 상태를 검증한다. 이 과제는 최초 작업자의 제한된 복구 권한만 다룬다. 기존 관제 기능이나 운영 트래픽을 변경하지 않는다.
