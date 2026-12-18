# 실습 16 · 다음 실험의 예산 확인

같은 주문 11건을 두 모델에 3회씩 보낸다고 가정한다. 실행당 한 번씩 호출하고 실패 시 한 번까지 재시도하면 최초 66회, 최대 132회다. [견적 API](../../src/rule_replay/experiments/quote.py)가 가상 단가로 계산한 상한은 396,000 microUSD다. 먼저 실행한 작업의 청구액이 아직 확인되지 않았다면 이 실험을 시작할 수 있을까?

## 시작

저장소 루트에서 실행한다. 새 브랜치는 처음 한 번만 만든다. 비용이 발생하는 외부 호출이나 별도 DB 설정은 없다.

```sh
git switch main
git pull --ff-only origin main
git switch -c practice/budget-16
uv sync --frozen
uv run --frozen pytest -q labs/16_budget/test_budget_setup.py
uv run --frozen python labs/16_budget/budget_demo.py
```

준비 검사 3개가 통과해야 한다. 처음에는 데모가 견적을 출력한 뒤 함수 작성을 안내한다.

## 직접 작성할 함수

[budget.py](budget.py)의 `check_budget(limit, events, requested) -> Budget` 본문을 작성한다. 외부 저장소를 읽거나 입력 객체를 변경하지 않는다.

- `limit`은 현재 총예산이다. 과거에 적용했던 한도는 알 수 없다.
- `events`는 이전 작업의 기록을 도착 순서대로 담은 튜플이다. 순서를 바꾸지 않는다.
- `requested`는 다음 실험에 필요한 최대 금액이다. 이 요청은 아직 예약되지 않았다.
- 모든 금액은 **1달러 = 1,000,000 microUSD** 단위다. 입력 금액은 0 이상의 정수만 받는다. 불리언, 실수, 문자열은 거부한다. 큰 금액도 정수로 정확히 계산한다.

### 작업 기록

`Event(job, kind, amount)`에서 `job`은 문자열 양끝의 공백을 `strip()`으로 제거한 뒤 사용한다. 대소문자를 구분하며 빈 ID는 거부한다. 한 ID는 한 작업에만 쓰인다.

| 사건 | 처리 기준 |
|---|---|
| `reserve` | 작업의 최대 금액을 예약한다. 정산 기록이 없으면 타임아웃이나 실패 이후에도 전액을 유지한다. |
| `settle` | 해당 작업의 예약을 해제하고 재시도까지 포함한 최종 청구액을 확정한다. 0은 무료로 확정된 경우다. 예약액을 넘은 실제 청구도 전액 반영한다. |
| 재전송 | 같은 작업에서 종류와 금액이 모두 같은 기록은 한 번만 반영한다. 정산 뒤 동일 예약이 늦게 도착해도 예약을 되살리지 않는다. |

정산보다 예약이 먼저 있어야 한다. 금액이 다른 동일 종류의 재전송, 선행 예약 없는 정산, 지원하지 않는 종류, 유효하지 않은 ID·금액에는 모두 `ValueError`를 발생시킨다. 작업이 섞여 있어도 각 작업의 이력을 따로 확인한다. 이미 한도를 넘었어도 끝까지 검증한다. 현재 한도가 과거 예약 합계보다 낮은 것 자체는 정상 입력이다.

### 반환값

| 필드 | 의미 |
|---|---|
| `spent` | 확정 청구액의 합 |
| `reserved` | 아직 정산되지 않은 예약액의 합 |
| `available` | 총예산에서 확정액과 미정산 예약액을 차감한 현재 잔액. 음수도 그대로 표시 |
| `shortfall` | 요청을 수용하기 위해 추가로 필요한 금액. 충분하면 0, 이미 적자면 그 적자까지 포함 |
| `allowed` | 현재 잔액으로 요청을 전액 충당할 수 있을 때만 `True`. 정확히 일치하면 허용 |

앞 네 필드는 정수다. 반환 시점의 잔액과 예약액에는 새 요청을 넣지 않는다. 이 함수는 판단만 수행한다.

### 예시

```python
from budget import Event, check_budget

events = (
    Event("first", "reserve", 500_000),
    Event("waiting", "reserve", 400_000),
    Event("first", "settle", 250_000),
    Event("first", "settle", 250_000),
)
print(check_budget(1_000_000, events, 396_000))
# Budget(spent=250000, reserved=400000, available=350000, shortfall=46000, allowed=False)
```

## 직접 작성할 테스트 두 개

[test_budget_custom.py](test_budget_custom.py)에서 필요한 이름을 가져오고 두 함수의 본문을 채운다.

1. 한 작업의 정산까지 끝낸 뒤 원래 예약 기록이 다시 도착하도록 한다. 재전송 전후의 전체 결과가 같고 예약액이 0인지 확인한다.
2. 정산 전에는 새 요청에 예산이 부족하고, 정산 후에는 잔액과 요청액이 정확히 일치하는 사례를 만든다. 전후 잔액, 부족액과 허용 여부를 검증한다.

## 검증과 제출

```sh
uv run --frozen ruff format labs/16_budget/budget.py labs/16_budget/test_budget_custom.py
uv run --frozen ruff check labs/16_budget
uv run --frozen python labs/16_budget/budget_demo.py
uv run --frozen pytest -q labs/16_budget
```

완성 후 준비 3개, 공개 51개, 직접 작성한 2개로 총 56개가 통과해야 한다. 제출 전 기본 CI에는 준비 검사만 포함된다. 실습 전체는 위 명령으로 별도 실행한다.

```sh
git add labs/16_budget/budget.py labs/16_budget/test_budget_custom.py
git commit -m "Check experiment budgets against reservations and settlements"
git push -u origin HEAD:practice/budget-16
```
