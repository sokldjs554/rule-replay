# 실습 14 · 검토 기준에 따라 비교 결과가 얼마나 달라질까?

같은 주문을 같은 방식으로 처리해도 정답표에 따라 검증 통과 여부가 달라진다. 실습 13에서 계산한 통과율 차이를 출발점으로 삼아, **몇 건의 판정 기준이 바뀌면 앞선 방식의 우위가 사라지는지** 확인한다.

## 준비

저장소 루트에서 시작한다. 작업 중인 변경은 먼저 저장한다. 새 브랜치를 만드는 명령은 한 번만 실행한다.

```sh
git fetch origin main
git switch --no-track -c practice/sensitivity-14 origin/main
uv sync --frozen
uv run --frozen pytest -q labs/14_sensitivity/test_sensitivity_setup.py
uv run --frozen python labs/14_sensitivity/sensitivity_demo.py
```

준비 검사 3개가 통과하고 연습용 입력과 ‘미구현’이 출력된다. DB, 검토자 제출 파일, API 키는 필요 없다.

## 직접 작성할 함수

[sensitivity.py](sensitivity.py)의 `analyze_sensitivity(rows)` 본문을 작성한다. 보정과 잠금은 별도로 호출한다. 입력은 한 분할에서 평가가 끝난 주문군들의 튜플이다.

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

## 직접 작성할 테스트 두 개

[test_sensitivity_custom.py](test_sensitivity_custom.py)에서 필요한 이름을 import하고 두 함수 본문을 채운다. 위 예시와 다른 데이터를 직접 만든다.

1. 행 순서를 바꾼 경우와 두 검토자의 위치를 맞바꾼 경우에 결과 전체가 각각 유지되는지 검사한다.
2. 기존 방식과 후보 방식의 위치를 바꾸면 세 효과가 모두 반대 부호가 된다. 최종 차이와 두 경계가 어떻게 바뀌는지, 최소 변경 건수는 유지되는지 확인한다. 최종 차이가 0이 아니고 우위를 없앨 수 있는 예를 사용한다.

## 검증과 제출

```sh
uv run --frozen pytest -q labs/14_sensitivity
uv run --frozen ruff format labs/14_sensitivity/sensitivity.py labs/14_sensitivity/test_sensitivity_custom.py
uv run --frozen ruff check labs/14_sensitivity
git add labs/14_sensitivity/sensitivity.py labs/14_sensitivity/test_sensitivity_custom.py
git commit -m "Implement reviewer sensitivity analysis and symmetry tests"
git push -u origin practice/sensitivity-14
```

기본 구성은 준비 3개, 공개 검사 39개, 직접 작성할 검사 2개다. 제출 전에는 기본 CI가 준비 검사만 실행하므로 위 폴더 전체 검사로 구현을 확인한다. 리뷰 후 [검토 기준별 재검증](../../docs/holdout.md#검토-기준별-재검증)에 연결한다.
