# 실습 17 · 같은 주문에서 두 모델의 검색 시간 비교

모델 B와 E가 같은 질문에 답할 때 E가 보통 몇 마이크로초 더 걸렸을까? 특히 오래 걸린 경우에는 어떨까? [재채점 대기열](../../README.md#재채점-대기열)에서 쓰는 원본 기록의 검색 시간을 비교한다. 대기열의 처리 시간이나 새 모델 호출 시간은 측정하지 않는다.

## 통합 결과

[제출한 구현](https://github.com/sokldjs554/rule-replay/commit/0f0034f013d3cda06632b0e944c14c8d53214e59)을 [검색 시간 비교 모듈](../../src/rule_replay/experiments/latency.py)에 옮겼다. [모델 비교](../../README.md#검색-시간-차이), 새 재채점 작업과 실습 데모가 같은 함수를 사용한다.

저장소 루트에서 다음 명령을 실행한다. API 키와 모델 다운로드는 필요 없다.

```sh
uv sync --frozen
uv run --frozen python labs/17_latency/latency_demo.py
uv run --frozen pytest -q labs/17_latency tests/test_latency.py tests/test_experiments.py tests/test_experiment_queue.py
```

## 함수 계약

`compare_latency(case_ids, rows, repeats)`는 입력 순서와 관계없이 원본 마이크로초 값으로 차이를 계산한다.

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
from rule_replay.experiments.latency import Timing, compare_latency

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

## 검증 범위

CI에 실습 테스트 59개를 포함했다. [직접 작성한 두 테스트](test_latency_custom.py)는 모델별 분포가 같아도 짝별 차이의 p95가 양수일 수 있음을 확인하고, 서로 다른 주문의 누락된 기록이 잘못 연결되는 것을 막는다.

[추가 검사](../../tests/test_latency.py)는 한 사례의 3회 × 2개 모델 각 칸에 기록 누락, 미측정, 0, 7을 넣은 4,096가지 조합과 1~200쌍에서의 백분위수를 검증한다. 정수 밀리초로 반올림하면 사라지는 1마이크로초 차이도 확인한다.
