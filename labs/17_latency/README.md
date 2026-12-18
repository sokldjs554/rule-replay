# 실습 17 · 같은 주문에서 두 모델의 검색 시간 비교

모델 B와 E가 같은 질문에 답할 때 E가 보통 몇 마이크로초 더 걸렸을까? 특히 오래 걸린 경우에는 어떨까? [재채점 대기열](../../README.md#재채점-대기열)에서 쓰는 원본 기록의 검색 시간을 비교한다. 대기열의 처리 시간이나 새 모델 호출 시간은 측정하지 않는다.

## 시작

저장소 루트에서 아래 명령을 실행한다. 새 브랜치는 처음 한 번만 만든다. API 키, 별도 DB, 모델 다운로드는 필요 없다.

```sh
git switch main
git pull --ff-only origin main
git switch -c practice/latency-17
uv sync --frozen
uv run --frozen pytest -q labs/17_latency/test_latency_setup.py
uv run --frozen python labs/17_latency/latency_demo.py
```

준비 검사 3개가 통과한다. 데모는 고정한 CPU 검색 기록 66행과 첫 행을 확인하고, 아직 구현하지 않은 함수를 안내한다.

## 직접 작성할 함수

[latency.py](latency.py)의 `compare_latency(case_ids, rows, repeats)` 본문을 작성한다. 입력 객체와 데이터 클래스의 구조를 유지하고 외부 파일이나 API에 접근하지 않는다.

| 입력 | 기준 |
|---|---|
| `case_ids` | 예정된 사례 ID의 튜플. 각 ID는 문자열 양끝의 공백을 `strip()`으로 제거한 뒤 비교한다. 대소문자는 구별한다. 빈 문자열과 정규화 후 중복은 거부한다. 빈 튜플은 허용한다. |
| `repeats` | 정수 3 또는 5. 사례가 없어도 검증한다. |
| `rows` | 임의 순서의 `Timing` 튜플. 각 행의 `case_id`에도 같은 정규화 규칙을 적용하고 계획에 없는 ID는 거부한다. |
| `repeat` | **0부터 시작**하는 정수다. 3회면 0·1·2, 5회면 0·1·2·3·4다. |
| `arm` | 기준 모델은 `"B"`, 후보 모델은 `"E"`다. 이 두 문자열만 허용한다. |
| `latency_us` | 0 이상의 정수 마이크로초 또는 측정 실패를 뜻하는 `None`. 0은 실제 측정값이다. |

정수 입력에 불리언, 실수, 숫자 문자열을 허용하지 않는다. 정규화한 `(case_id, repeat, arm)`이 중복되면 같은 값이거나 한쪽이 `None`이어도 거부한다. 잘못된 입력은 모두 `ValueError`로 거부한다. 비교 가능한 쌍이 없더라도 전체 입력을 검증한다.

## 반환값

같은 사례 ID와 회차에서 B와 E가 모두 측정된 경우만 한 쌍이다. 한쪽 또는 양쪽이 빠졌거나 측정값이 `None`이면 불완전한 쌍 하나로 센다. 다른 회차나 다른 사례의 측정값을 가져오지 않는다.

| `Latency` 필드 | 의미 |
|---|---|
| `planned` | 예정 사례 수 × 예정 반복 수 |
| `paired` | 측정값이 양쪽에 있는 쌍의 수 |
| `incomplete` | 전체 예정 쌍 중 불완전한 쌍의 수. 기록이 전혀 없는 사례도 포함한다. |
| `faster`, `tied`, `slower` | 각 쌍에서 후보 E의 시간이 B보다 짧은 횟수, 같은 횟수, 긴 횟수 |
| `p50_delta_us`, `p95_delta_us`, `p99_delta_us` | 각 쌍의 **E − B**를 모아 구한 50·95·99백분위수. 완전한 쌍이 0개일 때만 세 값 모두 `None`이다. |

모든 개수와 측정 결과는 정수다. 단위는 끝까지 마이크로초로 유지한다. 차이는 음수가 될 수 있다. 백분위수는 오름차순으로 정렬한 차이 n개 중 **1부터 세어 ⌈p × n / 100⌉번째** 값이다. 보간과 평균은 사용하지 않는다. 예를 들어 20쌍의 p95는 19번째 값이다. 모델별 백분위수를 먼저 구해 빼면 짝 정보가 사라진다.

## 입출력 예시

```python
from latency import Timing, compare_latency

rows = (
    Timing("R10", 1, "E", 135),
    Timing("R10", 2, "B", 170),
    Timing("R10", 0, "E", 80),
    Timing("R10", 1, "B", 100),
    Timing("R10", 0, "B", 100),
)
print(compare_latency(("R10",), rows, 3))
# Latency(planned=3, paired=2, incomplete=1, faster=1, tied=0, slower=1,
#         p50_delta_us=-20, p95_delta_us=35, p99_delta_us=35)
```

0회차 차이는 −20, 1회차는 +35다. 2회차는 E 기록이 없어 불완전하다. 위 값은 계산 방법을 설명하기 위한 예시다.

## 직접 작성할 테스트 두 개

[test_latency_custom.py](test_latency_custom.py)에서 필요한 이름을 가져오고 두 테스트 본문을 작성한다.

1. B와 E의 측정값을 각각 정렬하면 같아지지만 회차별 차이의 p95는 양수인 사례를 만든다. 더 빨라진 횟수와 느려진 횟수도 확인한다.
2. 같은 회차에서 한 사례는 B만, 다른 사례는 E만 남긴다. 두 사례가 잘못 짝지어지지 않는지 확인한다. 행 순서를 뒤집어도 전체 반환값이 같아야 한다.

## 검증과 제출

```sh
uv run --frozen ruff format labs/17_latency/latency.py labs/17_latency/test_latency_custom.py
uv run --frozen ruff check labs/17_latency
uv run --frozen python labs/17_latency/latency_demo.py
uv run --frozen pytest -q labs/17_latency
```

완성 후 준비 3개, 공개 검사 54개, 직접 작성한 검사 2개로 총 59개가 통과해야 한다. 제출 전에는 기본 CI에 준비 검사만 포함된다.

```sh
git add labs/17_latency/latency.py labs/17_latency/test_latency_custom.py
git commit -m "Compare paired retrieval latency across models"
git push -u origin HEAD:practice/latency-17
```
