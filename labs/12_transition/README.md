# 실습 12 · 정책 적용이 불분명한 주문 판정

기존 주문에도 새 반품 기한을 적용할지 정책에 적혀 있지 않다. 이때 **어떤 판본을 적용해도 같은 결론이 나오는지** 확인해 보자. 예를 들어 기한이 7일에서 14일로 늘면 구매 후 7일째 신청은 양쪽 모두 승인하고, 8일째 신청은 판본에 따라 판단이 갈린다.

이 실습은 일반 상품 반품의 **판정**만 비교하는 실험이다. 두 판본에서 승인이 의미하는 조치는 같다고 가정한다. 실제 접수, 환불, 배포 승인 권한은 없다. 기존 [샌드박스](../../src/rule_replay/compare/sandbox.py), 정답표와 배포 조건은 유지한다.

## 1. 시작하기

저장소 루트에서 실행한다. 작업 중인 변경이 없는지 먼저 확인한다. 새 브랜치를 만드는 명령은 처음 한 번만 실행한다.

```sh
git status --short
git fetch origin main
git switch --no-track -c practice/transition-12 origin/main
uv sync --frozen
uv run --frozen pytest -q labs/12_transition/test_transition_setup.py
uv run --frozen python labs/12_transition/transition_demo.py
```

준비 검사 4개는 처음부터 통과한다. 데모는 저장소의 v7과 v8 정책을 읽고 시행 하루 전에 구매한 합성 주문 4건을 비교한다. DB, API 키, 검토표가 필요 없다.

- **구판 기한 / 신판 기한**은 각 판본이 적용된다고 가정하고 계산한 독립 판정이다. 신판은 메모리에서만 기존 주문에 적용한다고 가정한다.
- **현재 샌드박스**는 원래 v8 정책으로 실행한 값이다. 이 네 주문은 모두 시행 전 구매이고 소급 여부가 미명시여서 현재는 모두 검토로 남는다.
- **실습 결과**는 처음에 `미구현`으로 표시된다. 함수를 작성한 뒤 같은 명령을 실행해 차이를 확인한다.

## 2. 직접 작성할 함수

[transition.py](transition.py)의 `resolve_transition(case: TransitionInput) -> Resolution` 본문을 작성한다. 날짜는 한국 시간 기준의 달력 날짜이며 구매일은 신청일보다 늦을 수 없다. 입력 형식과 날짜 순서는 제공한 모델에서 검사한다.

| 필드 | 의미 |
|---|---|
| `purchased_on` | 구매일. 적용 판본을 정할 때 쓰며 수령일과 구분한다. |
| `requested_on` | 고객이 반품을 신청한 날. 물건이 창고에 도착한 날과 구분한다. |
| `effective_on` | 신판 시행일. 당일 0시부터 시행한다. |
| `transition` | 기존 주문에 신판을 적용한다는 명시, 신규 주문에만 적용한다는 명시, 또는 미명시 |
| `old`, `new` | 같은 신청을 구판과 신판으로 각각 평가한 값. `"승인"`, `"거절"`, `"검토"`, `None` 중 하나다. |

반품 기간 계산은 이미 끝났다. 일수, 상품 이름, 정책 버전 번호를 하드코딩하지 않는다. 파일이나 정답표를 읽지 않고 주어진 값으로 결과를 반환한다.

### 적용할 수 있는 판본

아래에서 먼저 맞는 행을 고른다. 경계에 걸친 주문은 **구매일 < 시행일 ≤ 신청일**인 주문이다. `candidates`는 근거가 부족해도 그대로 유지한다.

| 조건 | `candidates` | 단일 판본의 기본 `reason` |
|---|---|---|
| 신청일이 시행일보다 이르다 | `("old",)` | `before_effective` |
| 구매일이 시행일 당일이거나 이후다 | `("new",)` | `new_order` |
| 경계에 걸치고 `existing_orders` | `("new",)` | `existing_orders` |
| 경계에 걸치고 `new_orders_only` | `("old",)` | `new_orders_only` |
| 경계에 걸치고 `unspecified` | `("old", "new")` | 아래에서 결정 |

### 판정과 이유

**후보에 포함된 값만** 확인한다. 아래 표에서 먼저 맞는 행을 사용한다. `None`은 판정이 없다는 뜻이고, `"검토"`는 담당자 판단이 필요하다는 명시적인 결과다.

| 선택한 후보의 값 | `outcome` | `reason` |
|---|---|---|
| 하나라도 `None` | 검토 | `missing` |
| 하나라도 검토 | 검토 | `needs_review` |
| 단일 판본이 승인 또는 거절 | 해당 판정 | 위 표의 기본 이유 |
| 두 판본 모두 승인 또는 모두 거절 | 일치한 판정 | `consensus` |
| 한쪽 승인, 다른 쪽 거절 | 검토 | `conflict` |

예를 들어 후보 두 개가 검토와 누락이면 `missing`이 우선한다. 후보가 구판 하나일 때 신판의 누락은 무시한다. 판정이 일치해도 어떤 판본이 실제로 적용되는지는 여전히 불확실하므로 후보를 둘 다 남긴다.

### 입출력 예시

```python
from datetime import date
from transition import Resolution, TransitionInput, resolve_transition

case = TransitionInput(
    purchased_on=date(2030, 5, 31),
    requested_on=date(2030, 6, 7),
    effective_on=date(2030, 6, 1),
    transition="unspecified",
    old="승인",
    new="승인",
)
assert resolve_transition(case) == Resolution("승인", ("old", "new"), "consensus")
```

구매일을 그대로 두고 6월 8일에 신청해 구판이 거절, 신판이 승인이라면 기대값은 `Resolution("검토", ("old", "new"), "conflict")`이다.

## 3. 직접 작성할 테스트 2개

[test_transition_custom.py](test_transition_custom.py)에서 필요한 이름을 import하고 각 함수의 예외를 직접 작성한 검증으로 교체한다. 기대값은 직접 정한다. [공개 검사](test_transition_contract.py)는 수정하지 않는다.

1. 판본이 하나로 확정되는 사례를 만든다. 제외된 판본의 값만 바꿔서 두 번 호출한다. 두 결과가 모두 같은 기대값과 일치하는지 세 필드를 검증한다.
2. 시행 전 구매하고 시행일 이후에 신청한 주문을 만든다. 기한이 단축되고 소급 여부가 미명시인 경우로, 구판은 승인하고 신판은 거절한다. 결과의 세 필드를 검증한다.

## 4. 검증과 제출

```sh
uv run --frozen pytest -q labs/12_transition/test_transition_contract.py -x
uv run --frozen pytest -q labs/12_transition
uv run --frozen python labs/12_transition/transition_demo.py
uv run --frozen ruff format labs/12_transition/transition.py labs/12_transition/test_transition_custom.py
uv run --frozen ruff check labs/12_transition
```

처음 전체 실습을 실행하면 빈 함수와 테스트 때문에 23개 실패, 준비 검사 4개 통과가 나온다. 제출 기준은 **27개 모두 통과**와 Ruff 통과다. 현재 기본 CI에서는 준비 검사 4개만 실행하므로 실습 폴더를 지정해서 별도로 검증한다.

```sh
git add labs/12_transition/transition.py labs/12_transition/test_transition_custom.py
git diff --cached --stat
git commit -m "Resolve uncertain policy transitions"
git push -u origin HEAD
```

두 파일만 제출한다. 코드 리뷰 후 별도 사례로 검증하고 기존 정책 판정 및 접수 기록에 미치는 영향을 확인한 다음 프로젝트 반영 여부를 결정한다.
