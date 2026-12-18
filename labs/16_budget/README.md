# 실습 16 · 다음 실험의 예산 확인

같은 주문 11건을 두 모델에 3회씩 보낸다고 가정한다. 실행당 한 번씩 호출하고 실패 시 한 번까지 재시도하면 최초 66회, 최대 132회다. [견적 API](../../src/rule_replay/experiments/quote.py)가 가상 단가로 계산한 상한은 396,000 microUSD다. 먼저 실행한 작업의 청구액이 아직 확인되지 않았다면 이 실험을 시작할 수 있을까?

## 통합 결과

[제출한 구현](https://github.com/sokldjs554/rule-replay/commit/6e1554ec8da52116c81180765cf98ab5127241eb)을 [예산 모듈](../../src/rule_replay/experiments/budget.py)에 옮겼다. 실습과 [모델 비교의 견적 화면](../../README.md#실험-비용-미리-계산)이 같은 함수를 사용한다. 서버에서 재시도까지 포함한 최대 비용을 계산해 새 요청 금액으로 사용한다. 외부 모델을 호출하거나 실제 비용을 예약하지 않는다.

```sh
uv sync --frozen
uv run --frozen python labs/16_budget/budget_demo.py
uv run --frozen pytest -q labs/16_budget tests/test_quote.py tests/test_budget_histories.py
```

## 함수 계약

`check_budget(limit, events, requested) -> Budget`은 입력된 이력만으로 다음 요청의 예산을 판단한다.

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
from rule_replay.experiments.budget import Event, check_budget

events = (
    Event("first", "reserve", 500_000),
    Event("waiting", "reserve", 400_000),
    Event("first", "settle", 250_000),
    Event("first", "settle", 250_000),
)
print(check_budget(1_000_000, events, 396_000))
# Budget(spent=250000, reserved=400000, available=350000, shortfall=46000, allowed=False)
```

## 검증 범위

[직접 작성한 두 테스트](test_budget_custom.py)를 포함해 실습 테스트 56개를 기본 CI에서 실행한다. 정산 이후 예약 재전송이 잔액을 바꾸지 않는지, 정산으로 풀린 잔액이 요청액과 정확히 일치할 때 허용되는지 확인한다.

[추가 검사](../../tests/test_budget_histories.py)는 두 작업, 두 종류의 기록, 금액 0과 3을 조합한 여덟 가지 사건을 0~5개 나열한 37,449개 이력을 검증한다. [견적 API 검사](../../tests/test_quote.py)는 정산 대기와 0원 확정, 허용 한계, 초과 청구, 잘못된 이력 및 클라이언트의 판단값 주입을 다룬다.
