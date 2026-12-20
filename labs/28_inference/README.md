# 실습 28 · 다중 비교와 표본 한계

모델 비교에서 네 요인을 함께 살펴볼 때 어느 차이에 통계적 근거가 있는지 계산한다. 이어서 **별도 가정**으로 독립적인 요청을 몇 건 관측해야 위반률 상한이 1% 아래로 내려가는지 확인한다. 두 문제의 표본은 서로 다르다.

## 시작

저장소 루트에서 실행한다. 서버, 모델 설치와 API 키가 필요 없다.

```bash
git switch main
git pull --ff-only origin main
git switch -c practice/inference-28
uv sync --frozen
uv run --frozen pytest -q labs/28_inference/test_inference_setup.py
uv run --frozen python labs/28_inference/inference_demo.py
```

환경 검사 **1개**가 통과해야 한다. 데모는 실습 13의 양측 정확 McNemar 검정 결과를 읽는다. 실제 저장된 합성 반품 기록은 설정 5개 × 주문군 11개 × 3회로 165건이다. 주문군 안에서 하나라도 틀리면 그 설정은 해당 주문군에서 실패한다. 화면의 필터와 무관하게 네 비교를 모두 포함한다.

| 키 | 변경 요인 | 개선 | 회귀 | 보정 전 p |
|---|---|---:|---:|---:|
| BE | 모델 | 0 | 2 | 0.5 |
| AB | 정책 | 0 | 0 | 1 |
| BC | 프롬프트 | 0 | 0 | 1 |
| BD | 검색 방식 | 0 | 0 | 1 |

## 직접 작성할 파일 두 개

[inference_stats.py](inference_stats.py)의 함수 본문 두 곳과 [test_inference_custom.py](test_inference_custom.py)의 테스트 두 곳을 작성한다. 표준 라이브러리와 테스트용 pytest만 쓴다. 데이터 클래스, 데모, 제공 테스트는 그대로 둔다.

### 1. holm(rows, alpha=0.05)

입력은 하나의 검정 묶음을 나타내는 `tuple[Hypothesis, ...]`이다. 출력은 **입력 순서**의 `tuple[Adjusted, ...]`이다. 각 행은 같은 키와 보정 p값, 귀무가설 기각 여부를 갖는다.

- 가설이 없거나 키가 문자열이 아니거나 비어 있거나 양끝에 공백이 있거나 중복되면 `ValueError`를 낸다. 키는 대소문자를 구별한다.
- p값은 0 이상 1 이하, alpha는 0 초과 1 미만이다. 유한한 int와 float만 허용한다. bool과 범위 밖 값, 잘못된 타입은 `ValueError`다. p값에만 예외로 결측 `None`을 허용한다.
- 전체 개수 m에는 결측도 포함한다. 계산할 때 결측은 p=1로 취급한다. 반환할 때는 그 위치에 `Adjusted(key, None, None)`을 둔다. 실제 p=1은 결측이 아니다.
- 작은 p부터 1로 시작하는 순위 i를 매긴다. Holm 보정값은 그 순위까지의 `(m − i + 1) × pᵢ` 중 최댓값이며 최대 1로 제한한다. 동점의 보정값은 같다.
- 반올림 전 보정값이 alpha **이하**면 `reject=True`다. 기각하지 못해도 두 설정의 동등성이 입증되지는 않는다.

예를 들어 키 A, B, C, D의 입력 p값이 순서대로 0.01, 0.04, 0.03, 0.20이면 기본 유의수준에서 다음을 반환한다.

```python
(
    Adjusted("A", 0.04, True),
    Adjusted("B", 0.09, False),
    Adjusted("C", 0.09, False),
    Adjusted("D", 0.20, False),
)
```

결측 예시로 `(None, 0.02, 0.2)`의 보정값은 `(None, 0.06, 0.4)`다. 결측을 먼저 빼면 두 번째 판정이 바뀐다.

### 2. zero_event_bound(n)

위반 확률이 같은 독립 시행 n건을 모두 확인했고 위반이 0건인 경우에만 쓴다. 미확인 사례와 같은 주문의 반복 실행을 n에 넣지 않는다. 위의 11개 합성 주문군을 이 함수에 전달하지 않는다.

- n은 0부터 1,000,000까지의 int다. bool, 실수, 범위 밖 값 등은 `ValueError`다.
- 0건이면 `SafetyBound(0, None, None)`을 반환한다.
- 양수일 때는 위반을 한 번도 보지 않을 확률이 0.05가 되는 위반률 u를 구한다. 즉 `(1 − u)ⁿ = 0.05`다. 이 u가 단측 95% 정확 상한이다.
- `SafetyBound(n, upper, below_one_percent)`에서 upper는 0~1 비율이다. 표시용 반올림 전에 상한이 0.01 **미만**인지 판정한다. 제공 테스트의 절대 오차 허용치는 1e-12다.

| 가정한 독립 표본 n | 상한 예시 | 1% 미만 |
|---:|---:|---|
| 100 | 0.02951304960704 | False |
| 298 | 0.01000243243768 | False |
| 299 | 0.00996914679290 | True |

위 표는 가정에 따른 계산이다. 운영 위반률 측정이나 자동 배포 승인에 사용하지 않는다.

### 3. 직접 작성할 테스트

1. 결측 하나를 포함한 가설 네 개의 순서를 바꾸고, 반환 순서가 각 입력과 일치하는지, 같은 키의 보정값과 기각 여부가 유지되는지 확인한다.
2. 위반 0건을 가정한 50건과 500건의 상한 크기와 1% 미만 여부를 모두 확인한다. 작은 표본은 기준을 넘고 큰 표본은 기준을 충족한다.

## 검증과 제출

```bash
uv run --frozen pytest -q labs/28_inference
uv run --frozen python labs/28_inference/inference_demo.py --score
uv run --frozen ruff check labs/28_inference
uv run --frozen ruff format --check labs/28_inference
```

작성 전에는 미구현으로 47개가 실패한다. 작성 후 목표는 환경 검사 1개, 제공 테스트 45개, 직접 작성한 테스트 2개로 **48개 통과**다. 저장소 기본 CI에는 제출 전까지 환경 검사만 포함한다.

```bash
git add labs/28_inference/inference_stats.py labs/28_inference/test_inference_custom.py
git diff --cached --stat
git commit -m "Implement Holm adjustment and zero-event confidence bounds"
git push -u origin practice/inference-28
```
