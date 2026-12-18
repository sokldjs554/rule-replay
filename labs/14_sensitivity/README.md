# 실습 14 · 검토 기준에 따라 비교 결과가 얼마나 달라질까?

같은 주문을 같은 방식으로 처리해도 정답표에 따라 검증 통과 여부가 달라진다. 실습 13에서 계산한 통과율 차이를 출발점으로 삼아, **몇 건의 판정 기준이 바뀌면 앞선 방식의 우위가 사라지는지** 확인한다.

## 통합 결과

[제출 코드](https://github.com/sokldjs554/rule-replay/commit/32b03acb84e0502113501d2fd76e25151a410f89)를 [분석 모듈](../../src/rule_replay/experiments/sensitivity.py)에 그대로 옮겼다. 실습과 [검토 기준별 재검증](../../docs/holdout.md#검토-기준별-재검증)은 이 함수를 함께 사용한다.

저장소 루트에서 공개 예시와 검사를 실행한다. DB 접속 정보, 검토자 제출 파일, API 키는 필요 없다.

```sh
uv sync --frozen
uv run --frozen python labs/14_sensitivity/sensitivity_demo.py
uv run --frozen pytest -q labs/14_sensitivity tests/test_sensitivity.py tests/test_paired_review.py
```

## 함수 계약

`analyze_sensitivity(rows)`는 한 분할에서 평가가 끝난 주문군들의 튜플을 받는다. 보정과 잠금은 별도로 호출한다.

한 행은 `Effect(family, final, review_a, review_b)`다. 세 숫자는 각각 최종 조정 기준, 최초 A 기준, 최초 B 기준에서 **후보 통과 여부 − 기존 통과 여부**를 나타낸다. 통과는 1점, 실패는 0점이다. 예를 들어 반품을 거절하고 접수를 만들지 않는 것이 정답이면 그 동작으로 통과할 수 있다.

| 값 | 기존 방식 | 후보 방식 |
|---|---|---|
| +1 | 실패 | 통과 |
| 0 | 둘 다 통과하거나 둘 다 실패 | 기존과 동일 |
| −1 | 통과 | 실패 |

- `family`는 문자열이다. 양끝 공백을 제거한 뒤 비어 있거나 중복이면 `ValueError`를 발생시킨다. 대소문자는 구분한다.
- 세 숫자 모두 정수 −1, 0, 1만 허용한다. 불리언, 실수, 문자열, 누락값 등은 `ValueError`다. 최종 결과가 동점이어도 모든 입력을 검사한다.
- 주문군마다 세 값 중 하나를 고를 수 있다. 어떤 주문은 최종값을 유지하고 다른 주문은 A 또는 B를 선택해도 된다. 최종값이 두 검토자의 값과 모두 다를 수도 있다. 한 주문군의 값을 두 번 더하거나 주문을 제외하지 않는다.

### 반환값

`Sensitivity(total, delta, lower, upper, min_changes)`를 반환한다. 차이는 모두 전체 주문군 수로 나눈 비율이다. 반올림하지 않는다.

| 필드 | 정의 |
|---|---|
| `total` | 주문군 수. 효과가 0인 행도 포함 |
| `delta` | 전부 최종값을 선택한 경우의 통과율 차이 |
| `lower`, `upper` | 주문별 선택을 모두 허용했을 때 가능한 차이의 최솟값과 최댓값 |
| `min_changes` | 최종 차이가 양수이면 0 이하, 음수이면 0 이상으로 만드는 데 필요한 최소 주문군 수. 최종값과 다른 값을 고른 행마다 비용 1 |

처음부터 동점이면 `min_changes=0`이다. 동점이나 역전이 불가능하면 `None`이다. 정확히 동점이 되지 않아도 역전되면 충분하다. 빈 입력은 `Sensitivity(0, None, None, None, None)`으로 처리한다. 1,001건 입력도 있으므로 선택 조합을 전부 나열하지 않는다.

### 예시

```python
from sensitivity import Effect, analyze_sensitivity

rows = (
    Effect("A", 1, 1, 0),
    Effect("B", 1, -1, 1),
    Effect("C", 1, 1, 1),
    Effect("D", 0, 0, -1),
    Effect("E", 0, 0, 1),
)
print(analyze_sensitivity(rows))
# Sensitivity(total=5, delta=0.6, lower=-0.2, upper=0.8, min_changes=2)
```

최종 차이는 3/5다. B의 효과를 −1로 바꾸면 1/5이 남고, A도 0으로 바꾸면 동점이 된다. 한 건만 바꿔서는 동점에 닿지 않는다. 이 범위는 검토 기준에 대한 민감도를 나타낸다. 통계적 신뢰구간으로 해석할 수 없다.

## 검증

- 실습 검사 44개를 기본 CI에서 실행한다. [직접 작성한 두 검사](test_sensitivity_custom.py)는 입력 순서와 검토자 교환에 따른 불변성, 비교 방향을 반대로 했을 때의 범위와 최소 변경 건수를 확인한다.
- [전수 검사](../../tests/test_sensitivity.py)는 주문군 1~3개의 입력 20,439개에 대해 선택지를 모두 열거해 결과를 대조한다. 실제 분석 함수는 각 주문군을 한 번씩 훑는다. 한 번의 변경으로 2점까지 줄일 수 있는 격차부터 계산한다.
- [통합 검사](../../tests/test_paired_review.py)는 두 검토자 기준에서 각각 개선과 회귀가 4건씩인 합성 사례를 포함한다. 전체 통과율 차이는 양쪽 모두 0이지만, 주문별로 기준을 다르게 적용하면 후보가 뒤처질 수 있다.
