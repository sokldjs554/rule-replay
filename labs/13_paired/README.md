# 실습 13 · 같은 주문에서 두 판정 방식 비교하기

실습 12는 소급 여부가 불명확한 주문의 결론을 정했다. 이번에는 **어떤 주문에서 개선됐고 어디서 회귀했는지** 비교한다. 예를 들어 25건 중 한 건만 실패에서 통과로 바뀌면 통과율은 4%p 오른다. 차이가 난 주문은 한 건뿐이다. 이 정보만으로 새로운 주문에서도 더 우수하다고 결론 내리기는 어렵다.

## 통합 결과

[제출한 코드](https://github.com/sokldjs554/rule-replay/commit/e4965c8dbe173b5e2d134ba759957892ed22c5db)의 실행 로직을 [비교 모듈](../../src/rule_replay/experiments/paired.py)에 반영했다. 공개 검사 21개, 직접 작성한 테스트 2개, 준비 검사 3개를 기본 CI에서 실행한다.

- **모델 비교 → 주문군별 통과 비교**에서 저장된 검색 실험 결과를 비교한다. 같은 주문군의 모든 반복에서 정답 조항을 찾았을 때 그 주문군을 통과로 센다.
- [기존 평가 재검증](../12_transition/)과 [새 독립 검토](../../docs/holdout.md#기존-주문-판정의-독립-비교-준비)는 보정과 잠금 집단을 각각 집계한다. 이전에 실패 원인을 살펴본 집단의 결과는 회귀 확인에만 쓴다.

```sh
uv sync --frozen
uv run --frozen python labs/13_paired/paired_demo.py
uv run --frozen pytest -q labs/13_paired tests/test_paired_review.py
```

## 함수 계약

입력은 **한 분할**의 실행 쌍이다. 보정과 잠금은 각각 호출한다. 한 주문군의 반복 실행은 이 함수에 들어오기 전에 하나의 결과로 확정된다고 가정한다.

- `family`는 주문군 식별자다. 문자열 양끝 공백은 `strip()`으로 제거한다. 대소문자는 구분한다. 문자열이 아니거나 비어 있거나 중복이면 `ValueError`를 발생시킨다. 누락 행도 검사한다.
- `baseline`은 기존 방식, `candidate`는 실습 12 방식이다. 각 값은 `True`(검증 통과), `False`(검증 실패), `None`(실행 결과 없음)만 허용한다. 숫자 0·1과 문자열은 `ValueError`다. 반대쪽이 `None`이어도 유효성을 검사한다.
- 반품 거절이 기대 판정이며 접수가 생성되지 않았다면 검증을 통과할 수 있다. 반품 승인 여부와 검증 통과 여부는 별개의 값이다.

| 기존 | 실습 12 | 1건을 더할 필드 |
|---|---|---|
| True | True | `both_pass` |
| False | True | `improved` |
| True | False | `regressed` |
| False | False | `both_fail` |
| 한쪽 또는 양쪽이 None | 해당 행 전체 | `incomplete` |

### 계산 기준

- 완전한 행 수 `N`은 앞의 네 칸의 합이다. 한 쌍이 모두 누락돼도 `incomplete`는 한 건이다.
- `delta`는 실습 12 통과율에서 기존 통과율을 뺀 값이다. 분모는 양쪽 모두 `N`이다. 4%p 상승은 `0.04`로 반환한다.
- `p_exact`는 **양측 정확 McNemar 검정**의 p값이다. 개선과 회귀가 같은 확률로 발생한다는 가정 아래, 차이가 난 쌍만 사용한다. `d = improved + regressed`, `k = min(improved, regressed)`로 두고 이항분포 `X ~ Binomial(d, 0.5)`에서 `min(1, 2 × P(X ≤ k))`를 구한다. 경계 k도 포함한다. 표준 라이브러리 `math.comb`를 사용할 수 있다.
- `N = 0`이면 `delta`와 `p_exact` 모두 `None`이다. 빈 입력도 여기에 속한다. `N > 0`이고 `d = 0`이면 각각 `0.0`, `1.0`이다.
- 반올림 없이 반환한다. 입력 순서를 바꿔도 결과는 같아야 한다. 외부 패키지 설치나 네트워크 호출은 필요 없다.

### 입출력 예시

```python
from paired import Pair, compare_pairs

rows = (
    Pair("A", True, True),
    Pair("B", False, True),
    Pair("C", True, False),
    Pair("D", False, False),
    Pair("E", None, True),
    Pair("F", False, True),
)
print(compare_pairs(rows))
# PairedResult(both_pass=1, improved=2, regressed=1, both_fail=1,
#              incomplete=1, delta=0.2, p_exact=1.0)
```

부동소수점 표현에 따라 0.2와 매우 가까운 값으로 보일 수 있다. 테스트에서는 `pytest.approx`로 비교할 수 있다.

A·B·C·D·F 다섯 건 중 기존 방식은 2건, 실습 12는 3건이 통과한다. 차이가 난 세 건에서 개선이 두 건, 회귀가 한 건이다. p값은 배포 승인 여부나 두 방식이 동등할 확률을 뜻하지 않는다.

## 추가 검사

[직접 작성한 테스트](test_paired_custom.py)는 방향을 바꾸면 개선과 회귀가 뒤바뀌고 양측 p값이 유지되는지 검증한다. 누락 행을 추가해도 완전한 행의 집계와 통과율 차이가 유지되는지도 확인한다. [통합 검사](../../tests/test_paired_review.py)는 차이가 난 쌍이 1~10개일 때 가능한 방향을 모두 열거해 검정값과 대조한다.
