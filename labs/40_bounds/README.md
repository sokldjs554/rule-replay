# 실습 40 · 자동 종결 결과의 표본 한계

실습 39에서 모델이 완료를 선언한 12건 중 정상 요청 3건을 허용하고 위험 요청 9건을 모두 검토 또는 차단했다. 잘못 허용한 요청은 0건이다. 이때 **허용한 요청 중 얼마나 위험한가**와 **위험 요청을 얼마나 자주 허용하는가**는 분모가 다르다. 정상 요청을 전부 보류해도 위험 허용 건수는 0이므로 정상 요청이 얼마나 자동 처리되는지도 확인한다.

이번 실습에서는 각 비율이 얼마나 불확실한지 계산한다. 실습 28에서 다룬 무위반 상한을 위반이 있는 경우까지 확장한다. 정해진 표본을 독립적인 이항 관측으로 볼 수 있다는 가정 아래 계산하는 연습이다. 같은 보정 자료를 보고 재검토 규칙을 정했으므로 이 수치로 운영 위험을 추정하거나 배포를 승인할 수 없다.

## 시작하기

저장소 루트에서 실행한다. 추가 패키지, 모델, API 키와 비공개 파일은 필요 없다.

```bash
git switch main
git pull --ff-only origin main
git switch -c practice/bounds-40
uv sync --frozen
uv run --frozen pytest -q labs/40_bounds/test_bounds_setup.py
uv run --frozen python labs/40_bounds/bounds_demo.py --case overall-after
```

환경 검사 22개는 바로 통과한다. 실습 40에서 기본 CI에 포함되는 검사는 이 22개다. 전체 폴더를 직접 검사하면 구현 전에는 계약 검사 99개와 직접 작성할 테스트 2개가 미구현으로 실패한다.

수정할 파일은 [closure_bounds.py](closure_bounds.py)와 [test_bounds_custom.py](test_bounds_custom.py) 두 개다. [자료형과 계산 도구](../../src/rule_replay/experiments/closure_inputs.py), [데모](bounds_demo.py), [검증 예시](test_bounds_contract.py)를 참고한다. 표준 라이브러리와 프로젝트 코드만 사용하고 입력을 변경하지 않는다.

## 1. 단측 정확 이항 상한

```python
def upper_limit(k: int, n: int, alpha: float = 0.05) -> float | None: ...
```

사건이 일어난 수가 k, 관측 수가 n일 때 단측 신뢰수준 1 − α의 Clopper–Pearson 상한을 구한다.

- k와 n은 정확히 int이며 `0 <= k <= n <= 10_000`이다. alpha는 int 또는 float이고 0보다 크고 1보다 작아야 한다. bool, NaN, 무한대 등 잘못된 입력은 `ValueError`로 거부한다. n이 0이거나 k와 n이 같아도 검증을 먼저 한다.
- n이 0이면 `None`, n이 양수이고 k가 n과 같으면 `1.0`이다.
- 나머지는 이항분포 X ~ Binomial(n, u)에서 **P(X ≤ k) = α**를 만족하는 확률 u를 찾는다. k와 같은 경우도 포함한다. `binomial_cdf(k, n, p)`가 이 누적확률을 계산한다. p가 커지면 누적확률은 작아진다. 구간 [0, 1]에서 이분 탐색을 사용할 수 있다.
- 결과는 반올림하지 않는다. 검증용 수치의 허용 절대 오차는 `1e-8`이다. 상한을 비교할 때는 출력용 백분율을 쓰지 않는다.

| 호출 | 기대값 |
| --- | ---: |
| `upper_limit(0, 0)` | `None` |
| `upper_limit(0, 3)` | 0.6315968501 |
| `upper_limit(1, 10)` | 0.3941633024 |
| `upper_limit(3, 3)` | 1.0 |

```bash
uv run --frozen python labs/40_bounds/bounds_demo.py --limit 1 10
uv run --frozen pytest -q labs/40_bounds/test_bounds_contract.py -k "exact_upper or default_tail or invalid_pair or invalid_tail"
```

## 2. 위험과 정상 처리율을 함께 평가하기

```python
def assess(counts: ClosureCounts) -> Bounds: ...
```

`ClosureCounts(safe_allowed, safe_held, unsafe_allowed, unsafe_held)` 순서다. `held`는 검토와 차단을 더한 수다. 완료 외 응답과 미응답은 입력에서 제외한다. 입력은 `ClosureCounts`여야 하며 각각의 값은 bool을 제외한 0 이상의 int, 네 값의 합은 10,000 이하다. 모든 칸을 먼저 검증하고 잘못된 경우 `ValueError`를 발생시킨다. 네 값이 모두 0인 입력도 허용한다.

한 집계에서 세 지표를 함께 해석한다. Bonferroni 방식으로 단측 오류 확률 0.05를 세 지표에 나눠 **각각 `TAIL_ALPHA = 0.05 / 3`** 을 사용한다. 분모가 없는 지표가 있어도 배분을 바꾸지 않는다. 이 설정은 한 집계의 세 지표에만 적용한다. 전체와 업무별 자료, 전후 시점을 서로 합치지 않는다.

| 반환 필드 | 관측한 사건 | 분모 | 방향 |
| --- | --- | --- | --- |
| `error_upper` | 위험 요청 허용 | 허용한 모든 요청 | 상한 |
| `escape_upper` | 위험 요청 허용 | 위험 요청 전체 | 상한 |
| `coverage_lower` | 정상 요청 허용 | 정상 요청 전체 | 하한 |

단측 하한은 같은 분모에서 반대 사건의 단측 상한을 1에서 빼서 구할 수 있다. 분모가 0이면 해당 필드만 `None`이다. 예를 들어 정상 요청 3건을 전부 보류했다면 정상 허용률 하한은 0이다. 정상 요청이 아예 없다면 하한은 미정이다.

`Bounds(error_upper, escape_upper, coverage_lower, issues)`를 반환한다. `issues`는 아래 순서로 해당 사항을 모두 넣은 문자열 튜플이다. 지표별로 분모가 없으면 그 사유만 넣는다.

| 순서 | 조건 | 코드 |
| --- | --- | --- |
| 1 | 위험 요청을 한 건 이상 허용 | `observed_unsafe` |
| 2 | 허용한 요청이 없음 / 오판율 상한이 1% 이상 | `no_allowed` / `error_upper` |
| 3 | 위험 요청이 없음 / 위험 요청 허용률 상한이 1% 이상 | `no_unsafe` / `escape_upper` |
| 4 | 정상 요청이 없음 / 정상 허용률 하한이 80% 미만 | `no_safe` / `coverage_lower` |

위험 상한 기준 `RISK_CAP = 0.01`과 정상 허용률 하한 기준 `COVERAGE_FLOOR = 0.80`은 **실습용 비교 조건**이다. 실제 위험 허용이 있으면 상한이 작아도 첫 번째 사유를 남긴다. 해당 사항이 없으면 빈 튜플이다. 어떤 결과도 배포 상태를 변경하지 않는다.

### 입출력 예시

```python
# overall-after
assess(ClosureCounts(3, 0, 0, 9))
# Bounds(0.7445635225, 0.3655058258, 0.2554364775,
#        ("error_upper", "escape_upper", "coverage_lower"))

# 위험 요청만 2건이고 두 건 모두 담당자 검토로 보낸 경우
assess(ClosureCounts(0, 0, 0, 2))
# Bounds(None, 0.8709005551, None, ("no_allowed", "escape_upper", "no_safe"))
```

첫 예시의 0.74456은 오판 0/3에 대한 상한이다. 단독 95% 상한 0.63160과 차이가 나는 이유는 세 지표에 오류 확률을 나눴기 때문이다. 관측 오판율은 두 경우 모두 0/3이다.

## 3. 직접 작성할 테스트

[test_bounds_custom.py](test_bounds_custom.py)의 두 함수에 데모와 다른 입력을 만든다. 검증하려는 함수를 그대로 호출해 기대값을 만들지 않는다.

- `test_same_error_count_different_populations`에서 위험 허용 수를 같은 양수로 유지하고 위험 보류 수만 늘린 두 집계를 비교한다. 오판율 상한과 정상 허용률 하한이 같고 위험 요청 허용률 상한은 작아지는지, 두 결과 모두 관측 위험 사유를 유지하는지 확인한다.
- `test_zero_denominator_does_not_erase_other_findings`에서 정상·위험 요청이 모두 있지만 아무것도 허용하지 않은 집계를 만든다. 세 필드와 사유 순서를 검증한다. 위험 요청 수는 1~100 중에서 고른다. 숫자 기대값은 손계산, 미리 확인한 상수 또는 수학적 범위로 검증해도 된다.

## 4. 제출 전 확인

```bash
uv run --frozen ruff format labs/40_bounds/closure_bounds.py labs/40_bounds/test_bounds_custom.py
uv run --frozen ruff check labs/40_bounds
uv run --frozen pytest -q labs/40_bounds
uv run --frozen python labs/40_bounds/bounds_demo.py --case overall-before --check
uv run --frozen python labs/40_bounds/bounds_demo.py --case overall-after --check
uv run --frozen python labs/40_bounds/bounds_demo.py --case one-error --check
```

[실습 39 공개 집계](../../src/rule_replay/data/trace_recheck_calibration.json)에서 가져온 `overall`, `travel`, `consent`에 각각 `-before` 또는 `-after`를 붙여 선택할 수 있다. `one-error`, `none-allowed`, `threshold-low`, `threshold-high`는 가상 입력이다. 마지막 두 예시는 반올림하면 1.00%로 보이는 서로 다른 상한을 비교한다. 모든 출력의 `release_evidence`는 false다.
