# 실습 24 · 동시 요청 처리량과 대기열

평가 API가 요청을 접수해도 결과가 바로 저장되지는 않는다. 5분이 끝나기 직전에 들어온 작업은 측정 종료 후에 끝날 수 있다. 이 작업을 처리량에 포함하면 고정 시간에 처리한 건수가 부풀려지고, 실패로 세면 오류율이 부풀려진다. 두 경우를 분리하고 워커 앞에 몇 건이 동시에 기다렸는지 구한다.

## 시작하기

저장소 루트에서 실행한다. 실습은 저장된 측정 자료만 읽는다. 로컬 서버나 부하 발생기, API 키가 필요 없다.

```bash
git switch main
git pull --ff-only origin main
git switch -c practice/load-24
uv sync --frozen
uv run --frozen pytest -q labs/24_load/test_load_setup.py
uv run --frozen python labs/24_load/load_demo.py
```

환경 검사 3개가 통과한다. 구현 전 데모는 동시 클라이언트 1·5·20·50·100개 단계의 기록 수와 DB 연결 최댓값, 첫 요청 한 건, 함수 작성 안내를 출력한다. [버전 관리 → 동시 요청 분석](../../README.md#동시-요청-분석)에서 측정 구간을 살펴볼 수 있다. [측정 조건과 재현 절차](../../docs/verification.md#실습-24--동시-요청-분석)는 선택 사항이다.

## 1. [load_stats.py](load_stats.py)의 summarize 구현

`summarize(rows, *, clients, window_us)`는 한 단계의 `tuple[Attempt, ...]`을 받아 `LoadStats` 하나를 반환한다. 데모가 단계별로 한 번씩 호출한다. 제공한 자료형과 함수 서명을 유지한다.

### 입력

시각은 **해당 단계의 시작을 0으로 한 정수 마이크로초(µs)**다. 실측 단계는 300,000,000µs다. 예제와 테스트에서는 더 짧거나 긴 구간도 사용한다. 모든 구간은 시작 시각을 포함하고 종료 시각을 제외한다.

| Attempt 필드 | 의미 |
|---|---|
| client | 단계 내 클라이언트 번호. 1부터 시작 |
| sequence | 이 클라이언트가 보낸 요청 순번. 1부터 시작 |
| start_us | 평가 접수 POST를 시작한 시각 |
| response_us | HTTP 응답 본문 수신 또는 전송 실패를 확인한 시각 |
| status | 202 접수, 429 요청 제한, 500~599 서버 오류, 0 HTTP 응답 없는 전송 실패 |
| worker_us | 접수한 작업의 워커 실행 시작 시각. 접수 실패 시 -1 |
| finish_us | 워커가 작업 처리와 DB 반영을 마치고 반환한 시각. 접수 실패 시 -1 |

`Attempt` 생성자가 각 필드의 자료형, 상태 코드와 한 행의 시각 순서를 이미 검증한다. 202라면 `start_us ≤ response_us ≤ worker_us ≤ finish_us`다. 그 외 상태라면 두 워커 시각은 모두 -1이다. 입력은 유효한 Attempt의 튜플이라고 가정한다.

**직접 검증할 조건**은 아래와 같다. 하나라도 위반하면 `ValueError`를 발생시킨다.

- `clients`와 `window_us`는 양의 정수다. bool, 실수, 문자열은 거부한다.
- 빈 입력, `client > clients`, `start_us >= window_us`, 같은 `(client, sequence)`의 중복은 거부한다. 내용이 같아도 중복이다.
- 부분 표본도 허용한다. 사용하지 않은 클라이언트 번호나 순번이 있어도 된다. 같은 순번을 다른 클라이언트가 쓰는 것은 허용한다. 실측 원본의 순번 연속성 및 DB 대조는 파일을 읽을 때 별도로 검사한다.

입력 순서와 무관하게 같은 결과가 나와야 한다. 입력을 변경하지 않는다.

### 반환값

| LoadStats 필드 | 정의 |
|---|---|
| attempts | 시작한 전체 요청 수 |
| accepted | HTTP 202 수. 응답이 측정 종료 뒤에 온 경우도 포함 |
| completed | 202 중 `finish_us < window_us`인 작업 수 |
| drained | 202 중 `finish_us >= window_us`인 작업 수 |
| throttled | 429 수 |
| server_errors | 500~599 수 |
| transport_errors | 0 수 |
| completed_rps | `completed × 1,000,000 / window_us`. 고정한 측정 구간의 초당 완료 건수 |
| error_rate | `(throttled + server_errors + transport_errors) / attempts` |
| server_error_rate | `server_errors / (attempts - transport_errors)`. HTTP 응답이 없으면 None |
| peak_waiting | 측정 구간 안에서 워커를 기다린 최대 동시 작업 수 |
| first_peak_us | 최대 대기 건수가 처음 관측된 시각. 대기한 작업이 없으면 None |
| meets_target | 클라이언트 20개이고 HTTP 응답이 있으면 5xx 비율이 **1% 미만**일 때만 True, 나머지 비율은 False. 다른 단계나 HTTP 응답 0건은 None |

건수와 시각은 int, 처리량과 비율은 반올림하지 않은 float다. 비율은 0~1로 나타낸다. 목표는 5xx만 평가한다. 예를 들어 응답이 모두 429라면 5xx 비율은 0이고 전체 오류율은 1이다. 이 경우 동시 20 단계의 `meets_target`은 True여도 성공적으로 처리한 요청은 0건이다. 배포 가능 여부와 구분한다.

### 대기열의 시간 경계

- 202 한 건은 `[response_us, worker_us)` 동안 대기한다. 측정 구간 `[0, window_us)`과 겹치는 부분만 센다. 클라이언트가 응답을 받기 전의 DB 내부 대기 시간은 알 수 없다.
- `worker_us == response_us`이면 대기 시간이 0이다. 워커가 이미 처리 중인 작업과 실패한 요청도 대기 건수에서 제외한다.
- 같은 시각에 여러 요청이 대기를 시작하거나 끝낼 수 있다. 그 시각의 모든 변경이 반영된 상태만 관측한다. 최초 최대 시각이 0이면 숫자 0을 반환한다.
- 큰 시각을 다룰 수 있어야 한다. 마이크로초마다 한 칸을 두거나 1µs씩 훑지 않는다.

### 검산 예시

```python
rows = (
    Attempt(1, 1, 0, 100_000, 202, 200_000, 400_000),
    Attempt(2, 1, 10_000, 150_000, 202, 400_000, 1_000_000),
    Attempt(3, 1, 800_000, 810_000, 429, -1, -1),
)
result = summarize(rows, clients=3, window_us=1_000_000)
```

기대 반환값은 다음과 같다.

```python
LoadStats(
    attempts=3,
    accepted=2,
    completed=1,
    drained=1,
    throttled=1,
    server_errors=0,
    transport_errors=0,
    completed_rps=1.0,
    error_rate=1 / 3,
    server_error_rate=0.0,
    peak_waiting=2,
    first_peak_us=150_000,
    meets_target=None,
)
```

150,000µs부터 200,000µs 직전까지 두 작업이 함께 대기한다. 두 번째 작업은 정확히 종료 시각에 끝나므로 drained에만 포함한다. 동시 3 단계이므로 5xx 목표 적용 대상에서 제외한다.

## 2. [test_load_custom.py](test_load_custom.py)의 테스트 두 개 작성

`from load_stats import Attempt, LoadStats, summarize`로 가져올 수 있다. 두 함수의 `raise NotImplementedError`를 직접 작성한 검사로 교체한다.

- `test_same_instant_does_not_create_a_phantom_peak`에서 한 작업의 대기가 끝나는 시각에 다른 작업의 대기가 시작되는 입력을 직접 구성한다. 순간적으로 대기 수가 부풀지 않는지 확인하고, 같은 최대값이 반복될 때 최초의 시각도 검증한다.
- `test_errors_and_late_completions_are_different`에서 정상 완료, 종료 후 완료, 429, 5xx, 전송 실패를 한 단계에 넣는다. 두 종류의 완료 건수, 처리량, 두 오류율을 각각 검증한다.

## 검증 및 제출

```bash
uv run --frozen ruff format labs/24_load/load_stats.py labs/24_load/test_load_custom.py
uv run --frozen ruff check labs/24_load
uv run --frozen pytest -q labs/24_load/test_load_contract.py
uv run --frozen pytest -q labs/24_load
uv run --frozen python labs/24_load/load_demo.py
```

환경 검사 3개, 공개 검증 44개, 직접 작성한 테스트 2개로 총 49개 통과가 목표다. 제출 전 기본 CI에서는 실습 폴더의 환경 검사와 별도 API 및 화면 검사를 실행한다.

```bash
git branch --show-current
git add labs/24_load/load_stats.py labs/24_load/test_load_custom.py
git diff --cached --stat
git commit -m "Measure fixed-window throughput, HTTP errors and peak queue depth"
git push -u origin practice/load-24
```
