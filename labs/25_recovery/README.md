# 실습 25 · 장애 탐지와 복구 시간

워커가 결과를 저장하기 전에 종료돼도 반품 접수는 이미 끝났을 수 있다. 이때 같은 요청을 다시 실행하면 접수가 중복될 수 있다. 작업 DB와 독립적인 모의 접수 원장을 대조해 정상 복구를 판정하고, 장애 탐지와 복구에 걸린 시간을 구한다.

## 통합 결과

[제출본](https://github.com/sokldjs554/rule-replay/commit/28baf954fc84afc8df2b80a8c4f8605a9f074a44)의 집계 함수와 반환형을 [실제 모듈](../../src/rule_replay/experiments/recovery_stats.py)에 그대로 옮겼다. 실습과 API는 같은 구현을 사용한다. 환경 검사 3개, 공개 검증 46개, 직접 작성한 테스트 2개를 기본 CI에서 실행한다.

저장소 루트에서 실행한다. 저장된 120회분 기록을 읽으므로 서버나 API 키가 필요 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/25_recovery
uv run --frozen python labs/25_recovery/recovery_demo.py
```

데모는 장애 유형별 집계와 각 p95에 해당하는 회차를 출력한다. [버전 관리 → 장애 복구 분석](../../README.md#장애-복구-분석)에서 워커 종료를 선택하면 탐지 p95는 19회차, 전체 복구 p95는 17회차에서 확인할 수 있다. [측정과 검증 절차](../../docs/verification.md#실습-25--장애-복구-분석)에 네 유형의 측정값을 정리했다.

## 집계 함수의 계약

`summarize(rows: tuple[Observation, ...]) -> RecoveryStats`는 한 종류의 장애만 받는다. API는 각 유형별로 함수를 한 번씩 호출한다.

### 입력

한 회차의 장애 주입 시각을 0으로 둔다. 시간 단위는 정수 마이크로초(µs)다. 1초는 1,000,000µs다.

| Observation 필드 | 의미 |
|---|---|
| fault | crash 워커 종료, disconnect DB 연결 단절, timeout 응답 시간 초과, duplicate 중복 콜백 |
| number | 같은 장애 종류 안에서의 회차 번호 1~30 |
| detected_us | 장애 주입부터 탐지까지 걸린 시간 |
| checked_us | 장애 주입부터 마지막 원장 확인까지 걸린 시간. 탐지 시간을 포함한다 |
| tickets | 최종 모의 원장에 남은 반품 접수 건수 |
| results | 최종 작업 DB에 남은 평가 결과 건수 |
| state | 작업의 최종 상태 completed, failed, unknown 중 하나 |

`Observation` 생성자가 필드 자료형, 값의 범위와 `0 ≤ detected_us ≤ checked_us`를 검사한다. 데모에서 전달하는 `Trial`은 추가 근거를 포함한 하위 자료형이다. 집계에는 표의 일곱 필드만 사용한다. 실측 외에도 미확인, 실패, 누락, 중복을 담은 합성 입력을 지원한다.

- 빈 입력, 서로 다른 장애 유형이 섞인 입력, 같은 회차 번호가 두 번 이상 있는 입력은 `ValueError`로 거부한다.
- 일부 회차만 있어도 된다. 순서를 바꿔도 같은 결과를 내고 원본을 수정하지 않는다. 걸린 시간이 같아도 서로 다른 회차는 각각 센다.
- **정상 복구**는 `state == "completed"`, `tickets == 1`, `results == 1`을 모두 만족한 경우다. 재시도 횟수는 중복 효과 건수에 포함하지 않는다.

### 반환값

| RecoveryStats 필드 | 계산 기준 |
|---|---|
| trials | 입력 회차 수 |
| verified | 정상 복구 회차 수 |
| duplicate_effects | 각 회차에서 첫 1건을 초과한 반품 접수 건수의 합. 실패·미확인 회차도 포함하며 다른 회차의 누락으로 상쇄하지 않는다. 평가 결과 중복은 정상 복구에서 제외하되 반품 접수 중복에 더하지 않는다 |
| detection_p95_us | 모든 회차의 탐지 시간 p95 |
| recovery_p95_us | 정상 복구 회차에 한해 장애 주입부터 최종 확인까지의 시간 p95 |
| after_detection_p95_us | 정상 복구 회차에 한해 각 회차의 탐지 시각부터 최종 확인까지 걸린 시간의 p95 |
| meets_target | 30회 미만이면 None. 30회이면 전부 정상 복구, 중복 효과 0건, recovery_p95_us가 120초 이하일 때만 True. 그 외에는 False |

각 p95에는 **최근접 순위법**을 사용한다. 해당 표본 n개를 오름차순으로 놓았을 때 1부터 세어 `ceil(0.95 × n)`번째 값이다. 보간하거나 반올림하지 않는다. 예를 들어 20개의 값에서는 19번째를 사용한다. 정상 복구가 한 건도 없으면 두 복구 p95는 모두 None이다. 0µs는 유효한 시간이다. 건수와 시간은 모두 int로 반환한다. 제공한 `TARGET_US`와 `TRIALS`를 사용할 수 있다.

### 검산 예시

```python
from recovery_stats import Observation, summarize

rows = (
    Observation(
        fault="crash",
        number=4,
        detected_us=10,
        checked_us=40,
        tickets=1,
        results=1,
        state="completed",
    ),
    Observation(
        fault="crash",
        number=2,
        detected_us=20,
        checked_us=90,
        tickets=1,
        results=1,
        state="completed",
    ),
    Observation(
        fault="crash",
        number=8,
        detected_us=100,
        checked_us=120,
        tickets=0,
        results=0,
        state="failed",
    ),
)
print(summarize(rows))
```

기대 결과는 다음과 같다.

```python
RecoveryStats(
    trials=3,
    verified=2,
    duplicate_effects=0,
    detection_p95_us=100,
    recovery_p95_us=90,
    after_detection_p95_us=70,
    meets_target=None,
)
```

8회차는 탐지 표본에만 들어간다. 정상 회차의 탐지 후 시간은 각각 30µs와 70µs다.

## 직접 작성한 테스트

[test_recovery_custom.py](test_recovery_custom.py)의 첫 번째 테스트는 전체 복구 p95에서 탐지 p95를 뺀 30µs와 회차별 차이의 p95인 110µs를 구분한다. 두 번째 테스트는 30회 중 17회차에만 반품이 두 번 접수된 경우다. 복구 p95가 0.5초여도 정상 복구가 29회이고 중복 접수가 한 건이므로 목표에 미달한다.
