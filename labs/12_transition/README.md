# 실습 12 · 정책 적용이 불분명한 주문 판정

기존 주문에도 새 반품 기한을 적용할지 정책에 적혀 있지 않다. 이때 **어떤 판본을 적용해도 같은 결론이 나오는지** 확인해 보자. 예를 들어 기한이 7일에서 14일로 늘면 구매 후 7일째 신청은 양쪽 모두 승인하고, 8일째 신청은 판본에 따라 판단이 갈린다.

이 실습은 일반 상품 반품의 **판정**만 비교하는 실험이다. 두 판본에서 승인이 의미하는 조치는 같다고 가정한다. 실제 접수, 환불, 배포 승인 권한은 없다. 기존 [샌드박스](../../src/rule_replay/compare/sandbox.py), 정답표와 배포 조건은 유지한다.

## 통합 결과

[제출 커밋](https://github.com/sokldjs554/rule-replay/commit/c96b981ae145c0cfc4e68a16bfafa3427d32835e)의 판정 함수는 [정책 모듈](../../src/rule_replay/policy/transition.py)로 옮겼다. 실습과 [실험 API](../../src/rule_replay/experiments/transition.py)가 같은 함수를 호출한다. 공개 테스트 21개, 직접 작성한 테스트 2개, 준비 검사 4개를 기본 CI에 포함한다.

저장소 루트에서 실행한다. 데모는 v8 시행 하루 전 구매한 일반 상품의 신청일만 바꾼다. DB 설정이나 API 키가 필요 없다.

```sh
uv sync --frozen
uv run --frozen python labs/12_transition/transition_demo.py
uv run --frozen pytest -q labs/12_transition tests/test_transition.py
```

**영향 지도 → 기존 주문 적용 실험**에서 구매일, 신청일과 신판 적용 가정을 바꿔 실행할 수 있다. 두 정책의 기한을 각각 계산한 후 후보를 정한다. 기존 v8 실행과 실험 실행은 별도의 임시 저장소를 사용한다. 두 정책 모두 거절할 때에는 어느 한 기한을 적용했다고 안내하지 않는다.

## 함수 계약

날짜는 한국 시간 기준의 달력 날짜이며 구매일은 신청일보다 늦을 수 없다. 입력 형식과 날짜 순서는 제공한 모델에서 검사한다.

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

## 회귀 검사

[직접 작성한 테스트](test_transition_custom.py)는 제외된 판본의 판정이 누락돼도 결과가 유지되는지, 기한이 단축되면 충돌을 탐지하는지 검증한다. [통합 검사](../../tests/test_transition.py)는 날짜 관계 6가지, 적용 조건 3가지, 판정 쌍 16가지의 288개 조합과 접수 기록을 검증한다.

## 이미 완료한 비공개 평가와 비교

`DATABASE_URL`이 해당 평가 DB를 가리키는 환경에서 실행한다. 원본 검토 폴더와 동결 시 출력한 평가 ID가 필요하다.

```sh
uv run --frozen python -m rule_replay.experiments.transition_audit "$REVIEW_DIR" "$HOLDOUT_ID"
```

두 분할 모두 이미 채점된 평가만 지원한다. 정책, 입력, 검토 의견과 기존 판정 기록의 해시를 확인한 뒤 분할별 통과 건수, 기존 통과 사례 중 새로 실패한 건수, 기대 접수 상태와 일치한 건수만 집계한다. 원문을 출력하거나 새 평가를 등록하지 않는다. 이미 관찰한 사례를 재사용하므로 이 결과는 회귀 확인에만 사용한다. 배포 판정에는 별도의 독립 평가가 필요하다.
