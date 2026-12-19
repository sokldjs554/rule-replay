# 실습 23 · 평가 API의 느린 요청 찾기

평가 접수 응답이 빨라도 사용자가 결과를 확인할 때까지는 더 오래 걸릴 수 있다. 같은 요청에서 측정한 세 시간을 분리하고, 일부 회차의 지연이 전체 평균에 가려지는지 확인한다. 이번 실습의 판정 대상은 **평가 접수 시간**이다.

## 시작하기

저장소 루트에서 실행한다. 실측 기록을 포함하므로 서버 실행, 부하 발생, 모델 설치, API 키가 필요 없다.

```bash
git switch main
git pull --ff-only origin main
git switch -c practice/tail-23
uv sync --frozen
uv run --frozen pytest -q labs/23_tail/test_tail_setup.py
uv run --frozen python labs/23_tail/tail_demo.py
```

환경 검사 3개가 통과한다. 데모는 3회 × 10,000건, 첫 표본, 구현 위치 안내를 출력한다. [버전 관리 → 평가 API 응답 시간](../../README.md#평가-api-응답-시간)에서 같은 기록의 분포를 확인할 수 있다. [측정과 재현 절차](../../docs/verification.md#실습-23--평가-api-응답-시간)는 선택 사항이다.

화면에서 **완료 확인까지 → 3회차 → 300 – 800**을 선택해 8,030번 작업을 확인해 보자. 접수는 277.836ms, 완료 확인까지는 385.226ms다. 이 한 건으로 회차의 목표 충족 여부를 결정할 수는 없다.

## 1. [tail_latency.py](tail_latency.py)의 summarize 구현

`summarize(samples, *, rounds, per_round)`는 회차별 결과를 담은 `tuple[RoundStats, ...]`를 반환한다. 기본 자료형과 함수 서명은 유지한다.

### 입력과 검증

`samples`는 아래 필드 순서로 만든 `Sample`의 튜플이다. CSV의 한 행이 같은 평가 작업 1건에 해당한다. 시간 단위는 모두 정수 마이크로초(µs)다. 1ms는 1,000µs다.

| 필드 | 의미 |
|---|---|
| round | 1부터 rounds까지의 회차 |
| sequence | 각 회차 안에서 1부터 per_round까지 부여한 번호 |
| submit_us | POST /v1/evaluations 전송 시작부터 HTTP 202 응답 본문 수신 완료까지 |
| status_us | 워커 실행 후 GET /v1/evaluations/{id} 전송 시작부터 HTTP 200 응답 본문 수신 완료까지 |
| completion_us | POST 시작부터 같은 작업의 완료 상태를 확인한 GET 종료까지. 위 두 요청과 그 사이의 처리를 포함한다. |

아래 조건을 어기면 부분 결과를 반환하지 않고 `ValueError`를 발생시킨다.

- 계획값 `rounds`와 `per_round`는 양의 정수다. 실측은 3과 10,000이지만 작은 예시 등 다른 크기에도 동작해야 한다.
- 번호는 위 범위 안의 정수다. 가능한 모든 `(round, sequence)` 조합이 정확히 한 번씩 있어야 한다. 빈 입력, 누락, 중복, 초과를 모두 거부한다.
- 세 시간은 각각 0 이상의 정수다. 두 요청은 순차적으로 실행하므로 `completion_us >= submit_us + status_us`여야 한다. 같은 값도 허용한다.
- 정수에는 bool, 실수, 문자열을 허용하지 않는다. 같은 시간값은 서로 다른 표본에서 얼마든지 반복될 수 있다.
- 입력 순서에 의존하거나 입력을 수정하지 않는다. 전체 표본을 하나로 합쳐 집계하지 않는다.

### 반환값과 판정 규칙

회차 번호 오름차순으로 회차당 `RoundStats(round_id, submit, status, completion, meets_target)` 하나를 반환한다.

- 각 시간 열을 **따로** 집계해 `Latency(p50_us, p95_us, p99_us)`에 넣는다. 각 값은 실제 관측한 정수 µs 그대로 반환한다. 완료 시간은 `completion_us` 열을 사용한다.
- 백분위수는 nearest-rank 방식이다. 표본 N개를 오름차순으로 놓았을 때 p백분위수는 1부터 세어 `ceil(p × N / 100)`번째 값이다. 예를 들어 20개의 p95는 19번째, 21개의 p95는 20번째 값이다. 보간하지 않는다.
- `meets_target`은 **접수 p95 ≤ 300,000µs 이고 접수 p99 ≤ 800,000µs**일 때만 `True`다. 경계값을 포함한다. 조회와 완료 시간은 보고만 한다. 이 목표는 로컬 실험용이며 배포 승인에 사용하지 않는다.

### 입력 및 기대 출력

```python
rows = (
    Sample(2, 2, 300_001, 1, 310_000),
    Sample(1, 1, 30, 5, 100),
    Sample(2, 1, 10, 50, 200),
    Sample(1, 2, 20, 9, 110),
)
result = summarize(rows, rounds=2, per_round=2)
```

```python
(
    RoundStats(1, Latency(20, 30, 30), Latency(5, 9, 9), Latency(100, 110, 110), True),
    RoundStats(
        2, Latency(10, 300_001, 300_001), Latency(1, 50, 50), Latency(200, 310_000, 310_000), False
    ),
)
```

두 번째 회차는 접수 p99가 허용 범위에 있지만 p95가 1µs 초과한다. 첫 회차에서 접수가 더 빠른 행은 조회가 더 느리다.

## 2. [test_tail_custom.py](test_tail_custom.py)의 테스트 두 개 작성

`from tail_latency import Latency, RoundStats, Sample, summarize`로 가져올 수 있다. 두 함수에 있는 `raise NotImplementedError`를 직접 작성한 검사로 교체한다.

- `test_nearest_rank_without_interpolation`에서 보간하면 실제 관측값과 다른 결과가 나오는 입력을 직접 만든다. 적어도 한 시간 열의 p50, p95, p99를 손으로 계산한 값과 비교한다.
- `test_pooling_can_hide_a_slow_round`에서 같은 건수의 두 회차를 만든다. 한 회차만 접수 목표에 실패하고, 같은 표본을 한 회차로 합쳐 순번을 새로 매기면 통과하는 상황을 구성한다. 두 번 호출해 회차별 판정과 합친 판정을 모두 검증한다. 작은 표본에서 p99가 최댓값이 될 수 있으니 표본 수와 지연 건수를 함께 고려한다.

## 검증 및 제출

```bash
uv run --frozen ruff format labs/23_tail/tail_latency.py labs/23_tail/test_tail_custom.py
uv run --frozen ruff check labs/23_tail
uv run --frozen pytest -q labs/23_tail/test_tail_contract.py
uv run --frozen pytest -q labs/23_tail
uv run --frozen python labs/23_tail/tail_demo.py
```

환경 검사 3개, 공개 검증 61개, 직접 작성한 테스트 2개로 총 **66개 통과**가 목표다. 구현 전에는 환경 검사와 별도 API·화면 검사만 기본 CI에서 실행한다.

```bash
git branch --show-current
git add labs/23_tail/tail_latency.py labs/23_tail/test_tail_custom.py
git diff --cached --stat
git commit -m "Summarize evaluation latency and check acceptance targets per round"
git push -u origin practice/tail-23
```
