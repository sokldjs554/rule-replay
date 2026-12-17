# 실습 13 · 같은 주문에서 두 판정 방식 비교하기

실습 12는 소급 여부가 불명확한 주문의 결론을 정했다. 이번에는 **어떤 주문에서 개선됐고 어디서 회귀했는지** 비교한다. 예를 들어 25건 중 한 건만 실패에서 통과로 바뀌면 통과율은 4%p 오른다. 차이가 난 주문은 한 건뿐이다. 이 정보만으로 새로운 주문에서도 더 우수하다고 결론 내리기는 어렵다.

## 시작하기

저장소 루트에서 작업한다. `git status --short`로 저장할 변경이 남아 있는지 확인한다. 브랜치 생성은 처음 한 번만 한다.

```sh
git status --short
git fetch origin main
git switch --no-track -c practice/paired-13 origin/main
uv sync --frozen
uv run --frozen pytest -q labs/13_paired/test_paired_setup.py
uv run --frozen python labs/13_paired/paired_demo.py
```

준비 검사 3개가 통과하고 공개 연습용 주문 6건과 ‘미구현’이 표시된다. DB, API 키와 검토자 파일은 필요 없다.

## 1. 직접 작성할 함수

[paired.py](paired.py)의 `compare_pairs(rows: tuple[Pair, ...]) -> PairedResult` 본문을 작성한다. 입력은 **한 분할**의 실행 쌍이다. 보정과 잠금은 각각 호출한다. 한 주문군의 반복 실행은 이 함수에 들어오기 전에 하나의 결과로 확정된다고 가정한다.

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

## 2. 직접 작성할 테스트 두 개

[test_paired_custom.py](test_paired_custom.py)에 필요한 import와 검증을 작성한다. 각 테스트의 `NotImplementedError`를 교체하고 기대값을 직접 정한다.

1. 개선과 회귀가 모두 있고 개수가 다른 표를 만든다. 두 방식을 맞바꾸면 개선과 회귀가 뒤바뀌고 `delta`의 부호가 바뀌며 `p_exact`가 유지되는지 검사한다.
2. 통과율 차이가 0이 아닌 완전한 표에 한쪽 누락과 양쪽 누락을 추가한다. 누락 건수만 늘고 나머지 여섯 필드가 유지되는지 검사한다.

## 3. 검증과 제출

```sh
uv run --frozen pytest -q labs/13_paired/test_paired_contract.py -x
uv run --frozen pytest -q labs/13_paired
uv run --frozen python labs/13_paired/paired_demo.py
uv run --frozen ruff format labs/13_paired/paired.py labs/13_paired/test_paired_custom.py
uv run --frozen ruff check labs/13_paired
```

처음에는 공개 21개와 직접 작성할 2개가 미구현으로 실패한다. **전체 26개 통과**와 Ruff 통과가 제출 기준이다. 제출 전 기본 CI는 준비 3개만 실행한다.

```sh
git add labs/13_paired/paired.py labs/13_paired/test_paired_custom.py
git diff --cached --stat
git commit -m "Compare paired order outcomes with the exact McNemar test"
git push -u origin HEAD
```

두 파일만 제출한다. 비공개 평가 입력은 실습에 사용하지 않는다. 제출 후 별도 검증과 코드 리뷰를 거쳐 비교 모듈에 통합한다.
