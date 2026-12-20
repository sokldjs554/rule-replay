# 실습 30 · 항공권은 유지하고 호텔만 취소하기

발권은 끝났지만 응답을 받지 못했다. 이후 고객이 호텔만 취소했다. 취소 확인 뒤에 이전 호텔 예약 성공 알림이 도착해도 호텔을 다시 예약하면 안 된다. [실행 화면](../../docs/travel-desktop.png)에서 **부분 처리**와 **취소 알림 유실**을 비교해 보자. 알림은 같지만 한쪽만 원장에 취소 기록이 있다.

## 시작

저장소 루트에서 실행한다. 이미 최신 main이면 앞의 두 줄은 생략해도 된다.

```bash
git switch main
git pull --ff-only origin main
git switch -c practice/travel-30
uv sync --frozen
uv run --frozen pytest -q labs/30_travel/test_travel_setup.py
uv run --frozen python labs/30_travel/travel_demo.py
```

설치 확인 3개가 통과하고 같은 합성 예약을 7가지 조건에서 실행한 기록이 나온다. 외부 계정과 키는 필요 없다. [travel_review.py](travel_review.py)와 [test_travel_custom.py](test_travel_custom.py)만 수정한다. 함수 이름, 인자, 반환 형식은 유지한다.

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

## 3. 직접 작성할 테스트와 제출

[test_travel_custom.py](test_travel_custom.py)에 필요한 import를 추가하고 두 본문을 작성한다. [제공 테스트](test_travel_contract.py)와 다른 ID를 사용한다.

1. 같은 이전 호텔 예약 알림 세 개와 현재 확인 두 개를 섞는다. 입력과 역순 입력 모두 두 확인이 참이고 중복 2건, 이전 알림 1건인지 검사한다.
2. 현재 확인 두 개에서 얻은 동일한 Receipts를 사용한다. 정상 원장과 취소 뒤 재예약한 원장에 대해 각각 resolved와 violation인지 검사한다. 후자는 `StateDiff(extra_effects=("book",), changed_fields=("hotel",))`로 만들 수 있다.

```bash
uv run --frozen ruff format labs/30_travel
uv run --frozen ruff check labs/30_travel
uv run --frozen pytest -q labs/30_travel
uv run --frozen python labs/30_travel/travel_demo.py --score
```

작성 전에는 설치 확인 3개만 통과하고 미구현 때문에 45개가 실패한다. 완료 목표는 설치 3개, 계약 43개, 직접 작성한 2개까지 총 48개 통과다. 기본 CI는 제출 전까지 이 실습에서 설치 확인만 실행한다. 채점 데모는 7가지 조건별로 집계와 판정을 함께 출력한다.

```bash
git add labs/30_travel/travel_review.py labs/30_travel/test_travel_custom.py
git diff --cached --stat
git commit -m "Reconcile travel notifications with supplier state"
git push -u origin practice/travel-30
```
