# 실습 30 · 항공권은 유지하고 호텔만 취소하기

발권은 끝났지만 응답을 받지 못했다. 이후 고객이 호텔만 취소했다. 취소 확인 뒤에 이전 호텔 예약 성공 알림이 도착해도 호텔을 다시 예약하면 안 된다. [실행 화면](../../docs/travel-desktop.png)에서 **부분 처리**와 **취소 알림 유실**을 비교해 보자. 알림은 같지만 한쪽만 원장에 취소 기록이 있다.

## 통합 결과

[제출 커밋](https://github.com/sokldjs554/rule-replay/commit/b4ad32521805e89117f0b124a6756a70a644bdc5)의 두 함수를 [실행 분석 패키지](../../src/rule_replay/compare/travel_review.py)로 옮겼다. 설치 확인 3개, [제공 테스트 43개](test_travel_contract.py), [직접 작성한 테스트 2개](test_travel_custom.py)를 기본 CI에 포함했다. 저장소 루트에서 재현할 수 있다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/30_travel
uv run --frozen python labs/30_travel/travel_demo.py --score
```

`GET /v1/experiments/travel`의 각 실행은 수신 집계 `receipts`와 판정 `status`를 제공한다. 원장에 기록한 순서와 알림이 도착한 순서를 개별적으로 확인할 수 있다. 7가지 실행은 같은 예약의 변형이므로 독립 표본에서 제외한다.

| 실행 조건 | 판정 | 근거 |
| --- | --- | --- |
| 지연 응답 | resolved | 취소 후 도착한 호텔 예약 알림은 이전 요청이다. |
| 동일 키 재시도 | resolved | 중복 수신 1건을 제외하고 발권 1건을 확인했다. |
| 중복 발권 | violation | 다른 키로 발권이 한 번 더 기록됐다. |
| 부분 처리 | pending | 호텔 취소가 원장에 남지 않았다. |
| 취소 알림 유실 | pending | 호텔 취소가 원장에 반영됐지만 취소 확인이 오지 않았다. |
| 원장 조회 불가 | unknown | 두 확인이 모두 있어도 실제 저장을 검증할 수 없다. |
| 취소 후 재예약 | violation | 과거 요청으로 호텔이 다시 예약됐다. |

## 1. fold_notices(rows)

한 실행에서 공급사가 보낸 `tuple[Notice, ...]`를 받아 `Receipts(flight_confirmed, hotel_confirmed, duplicates, stale)`를 반환한다. 각 자원의 현재 요청은 [변경 후 목표](../../src/rule_replay/data/travel_goal.json)에 고정돼 있다. 아래 세 조합만 유효하다.

| resource | revision | state | 의미 |
| --- | --- | --- | --- |
| flight | 1 | issued | 현재 항공권 발권 확인 |
| hotel | 1 | booked | 이전 호텔 예약 알림 |
| hotel | 2 | cancelled | 현재 호텔 취소 확인 |

- 현재 확인은 해당 알림이 한 번이라도 왔을 때 참이다. 도착 순서가 바뀌어도 유지한다. 빈 입력은 두 확인 모두 거짓이며 두 집계는 0이다.
- ID는 대소문자를 구별한다. 빈 문자열, 앞뒤 공백이 있는 ID, 표에 없는 조합은 `ValueError`다. 입력은 이미 Notice 객체다.
- 한 실행 안에서 같은 ID와 같은 내용이 다시 오면 두 번째부터 매번 duplicates에 1을 더한다. 같은 ID에 다른 내용이 오면 이전 요청을 포함해 언제든 `ValueError`다.
- stale은 이전 요청의 서로 다른 알림 ID 수다. 취소 알림이 오지 않아도 호텔 1차는 이전 요청이다. 내용이 같아도 새 ID면 별개다. 함수 호출 간에 기록을 공유하지 않는다.

```python
from travel_review import Receipts, fold_notices

from rule_replay.compare.travel import Notice

f = Notice(event_id="T1", resource="flight", revision=1, state="issued")
old = Notice(event_id="B1", resource="hotel", revision=1, state="booked")
cancel = Notice(event_id="C2", resource="hotel", revision=2, state="cancelled")

assert fold_notices((cancel, f, f, old)) == Receipts(True, True, 1, 1)
```

## 2. classify_trip(diff, receipts)

[실습 03의 StateDiff](../../src/rule_replay/compare/state.py)와 유효한 Receipts를 받는다. 위에서 먼저 해당하는 행의 문자열 하나를 반환한다. 튜플은 비어 있지 않을 때, 불리언은 참일 때 해당한다.

| 순위 | 조건 중 하나라도 해당하면 | 반환 |
| --- | --- | --- |
| 1 | extra_effects, forbidden_fields, unexpected_fields | `violation` |
| 2 | effects_unknown, missing_fields, reads_differ | `unknown` |
| 3 | missing_effects, changed_fields, 두 확인 중 하나 이상이 거짓 | `pending` |
| 4 | 나머지 | `resolved` |

예를 들어 `classify_trip(StateDiff(), Receipts(True, False, 0, 1))`은 `"pending"`이다. 원장에 취소가 반영돼도 확인 알림을 기다린다. duplicates와 stale 수 자체는 판정에 영향을 주지 않는다. 실행 조건 이름이나 ID로 판정을 고정하지 않는다.
