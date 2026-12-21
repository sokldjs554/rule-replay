# 실습 44 · 카나리 확대가 멈춘 이유와 추가 관측

[실습 26](../26_rollout/)에서 정상 전환 3회와 관측 중단 1회가 미완료로 남았다. 5% 카나리의 첫 확대를 요청하거나 관측 공백을 주입하기 직전으로 돌아가서, 정해진 예산 안에 어떤 조치를 취해야 하는지 결정한다.

## 시작하기

저장소 루트에서 실행한다. 서버, 별도 데이터베이스, 모델이나 API 키는 필요 없다.

```bash
git switch main
git pull --ff-only origin main
uv sync --frozen
uv run --frozen pytest -q labs/44_followup tests/test_followup_report.py
uv run --frozen python labs/44_followup/followup_demo.py
uv run --frozen python labs/44_followup/followup_demo.py --case normal-04 --tail steady
```

[제출한 두 함수](https://github.com/sokldjs554/rule-replay/commit/1ff66aa6cb633b03618f80d68c58acff906ec07a)를 [패키지](../../src/rule_replay/experiments/followup.py)에 그대로 옮겼다. [실습 모듈](followup.py)과 API가 같은 함수를 사용한다. [입력 자료형](../../src/rule_replay/experiments/followup_inputs.py), [검증 예시](test_followup_contract.py), [실측 조건](../../docs/verification.md#실습-26--배포-차단-및-복구-기록)을 참고한다.

## 관찰한 문제

원본 100회는 통과 96회, 중대 오통과 0회, 미완료 4회다. 판정 대상은 이 중 정상 전환 20회와 관측 중단 20회의 **첫 5% 단계**다. 한 구간은 5분이며 각 회차의 첫 6개 구간만 사용한다.

| 회차 | 6구간 후보 합계 | 6번째 기준 p95 | 6번째 후보 p95 | 후보 / 기준 |
| --- | ---: | ---: | ---: | ---: |
| normal-04 | 372건 | 3,052 ns | 4,652 ns | 1.52배 |
| normal-07 | 355건 | 3,125 ns | 5,204 ns | 1.67배 |
| normal-17 | 354건 | 3,387 ns | 5,223 ns | 1.54배 |
| gap-16 | 365건 | 3,136 ns | 6,841 ns | 2.18배 |

네 회차 모두 6번째 기준·후보 오류 수는 0건이었다. 후보 표본 수는 충분했지만 최신 구간의 지연 기준을 초과했다. 정상 전환 3회는 확대 요청이 거부됐다. gap-16은 7번째 구간에 공백을 주입하기 전부터 확대할 수 없었다. 이 회차에서는 공백 자체가 차단 원인이었는지 분리할 수 없다. 지연은 합성 대화의 로컬 라우팅 시간이다. 기록만으로 지연의 물리적 원인을 특정할 수 없다.

이번 개선안은 확대나 공백 주입을 서두르지 않고 **미리 정한 추가 관측 예산** 안에서 다음 판단 시점을 찾는 것이다. 원본의 이후 이벤트를 사용하지 않는다. 데모의 `recorded`는 저장 기록, `hypothetical`은 가상 조건이다. `original_ready`와 `original_verdict`는 결과를 대조하는 데만 쓰며 학습자 함수에 전달하지 않는다. 기존 100회의 판정이나 승인 기준은 변경하지 않는다.

## 1. 구간 진단

```python
def classify_window(reading: Reading) -> Signal: ...
```

`Reading(slot, baseline, candidate, critical=False)`은 한 구간을 나타낸다. 두 집단의 측정값은 각각 `Arm(count, errors, p95_ns)`이거나 자료가 없으면 `None`이다. 각 오류율의 분모는 해당 집단의 요청 수다.

| 우선순위 | 조건 | 반환값 |
| --- | --- | --- |
| 1 | 중대 위반이 확인됨. 자료가 빠졌어도 우선 | `critical` |
| 2 | 기준 또는 후보 중 한쪽 이상 측정값이 없음 | `missing` |
| 3 | 오류율과 지연이 모두 기준을 초과 | `both` |
| 4 | 후보 오류율이 기준보다 2%p 넘게 높음 | `errors` |
| 5 | 후보 p95가 기준 p95의 1.5배를 초과 | `latency` |
| 6 | 그 외 | `steady` |

정확히 2%p 또는 1.5배인 값은 해당 기준을 통과한다. 소수 반올림 없이 정수로 비교한다. 기준 지연이 0인 경우에도 같은 규칙을 적용한다. 두 함수 모두 지정된 입력 자료형이 아니면 `ValueError`를 발생시킨다. 필드의 형식과 범위는 제공된 생성자가 검사한다.

```python
from rule_replay.experiments.followup_inputs import Arm, Reading, checkpoints, simulate

classify_window(Reading(1, Arm(100, 1, 1000), Arm(100, 3, 1500)))
# "steady"
classify_window(checkpoints()["normal-04"].history[-1])
# "latency"
```

```bash
uv run --frozen pytest -q labs/44_followup/test_followup_contract.py -k classification
uv run --frozen python labs/44_followup/followup_demo.py --case normal-07 --signals
```

## 2. 처음 결정할 수 있는 다음 행동

```python
def plan_followup(study: Study) -> Plan: ...
```

`Study(goal, history, extra=(), budget=1)`을 받는다. `goal`은 정상 전환 실험 `normal` 또는 공백 효과를 분리하는 실험 `gap`이다. `history`는 1~6번째 구간이다. `extra`는 7번째부터 이어지는 가상 관측 튜플이다. 공백은 구간 번호를 건너뛰지 않고 측정값을 `None`으로 넣는다.

`budget`은 실습에서 가정하는 추가 관측 구간 수다. 기본 1구간, 최대 7구간이다. 7구간은 공백 1개와 새 관측 6개를 시험하기 위한 실습 상한이다. 최초 6개는 예산에 포함하지 않는다. 공백도 추가 구간을 하나 사용한다. 예산이 0이면 추가 관측을 사용하지 않는다.

**구간별 집계**

- 직접 구현한 `classify_window`를 사용한다. `steady`, `errors`, `latency`, `both`는 모두 측정값이 있는 구간이다. 연속 구간 수와 후보 요청 합계에 포함한다. 최근 6개로 집계를 자르지 않는다.
- `missing`은 연속 구간 수와 후보 요청 합계를 0으로 되돌리고 저하의 연속성도 끊는다. `critical`은 즉시 복구 대상이며 이 실습의 반환 집계는 둘 다 0으로 둔다.
- `errors`, `latency`, `both`를 저하로 본다. 연속한 두 구간의 저하 사유가 달라도 연속 저하다. 중간에 정상 구간이 있으면 연속 저하가 끊긴다.

**결정 우선순위**

1. 중대 위반 한 번 또는 연속 두 구간 저하는 즉시 `rollback`이다. 6번째 이전에도 적용한다. 두 번째 저하 구간은 집계에 포함한다.
2. 연속 측정 구간이 6개 이상이고 그 구간들의 후보 합계가 200건 이상이며 현재 신호가 `steady`이면 목표에 따라 선택한다. `normal`은 `recheck`로 실제 확대 요건 재확인을 권고한다. `gap`은 `probe_gap`으로 통제된 공백 시험을 시작할 수 있는 시점을 알린다. 공백 시험의 성공 여부는 이후 별도 확인이 필요하다.
3. 위 두 조건에 해당하지 않으면 제공된 추가 입력을 예산 안에서만 순서대로 살펴본다. 더 읽을 수 있는 입력이 없을 때 예산이 남아 있으면 `observe`, 소진했으면 `hold`다. 남은 관측을 만들어 내거나 예산을 늘리지 않는다.

첫 복구 또는 재확인 가능 시점에서 멈춘다. 이후의 관측으로 결정을 뒤집지 않는다. 예산의 마지막 구간에서도 1·2번을 먼저 확인한다.

`Plan(action, signal, slot, windows, candidates)`에는 행동, 마지막으로 소비한 구간의 신호와 번호, 그 시점의 연속 구간 수와 후보 요청 합계를 담는다. 시험 입력은 해당 시점의 5% 단계로 한정한다. 운영에서는 승인 유효성, 버전, 잠금 평가, 관측 최신성 등 실제 배포 서비스의 검사를 모두 거쳐야 한다. 이 함수는 어떤 배포 작업도 실행하지 않는다.

```python
point = checkpoints()["normal-04"]
plan_followup(simulate(point))
# Plan("observe", "latency", 6, 6, 372)
plan_followup(simulate(point, "steady"))
# Plan("recheck", "steady", 7, 7, 432)
plan_followup(simulate(point, "errors"))
# Plan("rollback", "errors", 7, 7, 432)
plan_followup(simulate(checkpoints()["gap-16"], "steady"))
# Plan("probe_gap", "steady", 7, 7, 425)
```

데모는 `--case normal-01`부터 `normal-20`, `gap-01`부터 `gap-20`까지 지원한다. `--tail`은 추가 자료 없음(`none`), 정상(`steady`), 지연(`slow`), 오류(`errors`), 중대 위반(`critical`), 자료 공백(`missing`), 공백 뒤 정상 6구간(`rebuild`) 중에서 선택한다.

```bash
uv run --frozen python labs/44_followup/followup_demo.py --case normal-04 --tail steady --check
uv run --frozen python labs/44_followup/followup_demo.py --case normal-07 --tail errors --check
uv run --frozen python labs/44_followup/followup_demo.py --case gap-16 --tail rebuild --budget 7 --check
```

## 3. 직접 작성한 테스트

[test_followup_custom.py](test_followup_custom.py)에 [계약 검사](test_followup_contract.py)와 다른 입력을 작성한다. 함수는 `from followup import classify_window, plan_followup`으로 불러온다.

1. `test_unequal_traffic_at_both_boundaries`에서 기준과 후보의 요청 수를 다르게 설정한다. 두 기준에 동시에 정확히 걸칠 때, 후보 오류만 한 건 늘릴 때, 지연만 1ns 늘릴 때, 둘 다 늘릴 때의 신호를 각각 확인한다.
2. `test_gap_resets_progress_and_cannot_erase_rollback`에서 단일 저하 → 자료 공백 → 다른 저하까지는 복구가 발생하지 않고 집계가 새로 시작하는지 확인한다. 이어서 한 번 더 저하된 뒤 정상으로 돌아오는 입력을 넣어 두 번째 연속 저하에서 멈추는지 검증한다. 두 경우 모두 반환한 `Plan`의 다섯 필드를 비교한다.

## 4. 통합 검증

```bash
uv run --frozen ruff format --check labs/44_followup src/rule_replay/experiments/followup*.py
uv run --frozen ruff check labs/44_followup
uv run --frozen pytest -q labs/44_followup
```

기본 CI에 준비 검사 38개, 계약 검사 108개, 직접 작성한 테스트 2개를 포함한다. [통합 검사](../../tests/test_followup_report.py)에서는 저장된 신호와 판정, 모든 조건과 한도의 조합, API 입력 검증과 원본 보존을 확인한다.

배포 관제 → 배포 차단 및 복구 기록 → 추가 확인에서 회차를 선택한다. ‘5% 카나리 추가 관측’에서 가상 조건과 한도를 조정한다. 서버에서 `GET /v1/experiments/rollout-followup?case=gap-16&tail=rebuild&budget=7`로 같은 결과를 읽을 수 있다. CLI의 `hypothetical.extra`는 제공한 가상 입력 전체이고 API의 `hypothetical.consumed`는 실제 판단에 사용한 부분이다. [검증 결과](../../docs/verification.md#실습-44--카나리-추가-관측)
