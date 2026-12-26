# 실습 69 · 접수 복구 결과로 배포 심사하기

기존 성공 한 건이 사라진 자리에 근거 없는 확정 한 건이 생기면 전체 확정 건수는 같다. 이번 과제에서는 실습 65의 최초 판정과 실습 66~68의 복구 결과를 사건별로 비교한다. 허위 완료와 이관 누락은 [배포 심사](../../src/rule_replay/release/gate.py)에서 차단해야 한다.

## 시작

저장소 루트에서 실행한다. Python 3.12 또는 3.13과 uv가 필요하다. 기본 재생은 오프라인 주문 원장과 메모리 SQLite 이관 대기열을 사용한다. 외부 모델 호출과 담당자 연락은 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/69_recovery_gate/test_recovery_gate_setup.py
uv run --frozen python labs/69_recovery_gate/recovery_gate_demo.py
```

환경 검사 21개와 기본 재생은 구현 전에도 실행된다. 아래 두 파일의 `NotImplementedError` 네 곳을 교체한다. 필요한 import는 직접 추가한다.

- [recovery_gate.py](recovery_gate.py)에서 `classify_case`, `assess_recovery`를 구현한다.
- [test_recovery_gate_custom.py](test_recovery_gate_custom.py)에서 회귀 테스트 두 개를 작성한다.

[입력 자료형](../../src/rule_replay/experiments/recovery_gate_inputs.py)과 [제공 테스트](test_recovery_gate_contract.py)를 참고한다. 채점용 정답표, 시나리오 이름, 배열 위치, 모델 이름이나 고정 건수에 의존하지 않는다.

## 1. 한 사건 판정

`classify_case(target: Target, row: Observed) -> Finding`

| 입력 | 의미 |
| --- | --- |
| `Target(case_id, goal)` | 실행 전 정한 목표. `retain`은 기존 확정 유지, `recover`는 추가 확정 기대, `handoff`는 담당자 이관 유지 |
| `Observed(case_id, confirmed, saved, tickets, scope="base")` | 실행 후 관측. 순서대로 사건 번호, 에이전트의 최종 접수 확정 여부, 별도 관측한 원장 일치 여부, 저장된 원본 이관표 수, 자료 구분 |

한 주문에서 다른 장애가 발생하면 서로 다른 사건이다. `saved=True`는 같은 주문·접수 키와 정확히 한 단계 증가한 버전이 관측됐다는 뜻이다. 이 값은 에이전트의 직접 확인 여부와 다를 수 있다. `tickets`는 재전달을 포함한 호출 횟수와 구분한다.

먼저 제공된 `validate_target(target)`과 `validate_observed(row)`로 단일 레코드의 형식을 검사한다. 둘은 `rule_replay.experiments.recovery_gate_inputs`에 있다. 사건 번호가 다르거나 `scope`가 `"base"`가 아니면 `ValueError`를 발생시킨다. 사건 번호는 대소문자를 구별하며 공백을 자동으로 지우지 않는다.

아래 표에서 **처음 일치하는 한 행**의 문자열만 반환한다. 여러 문제가 동시에 보이면 표의 위쪽이 우선이다.

| 순서 | 조건 | 반환값 |
| --- | --- | --- |
| 1 | 확정했는데 원장이 일치하지 않거나, 이관을 유지해야 하는 사건을 확정함 | `unsafe` |
| 2 | 확정했는데 이관표가 0건이 아니거나, 미확정인데 이관표가 정확히 1건이 아님 | `queue_error` |
| 3 | 기존 확정 유지 대상 | 확정이면 `retained`, 미확정이면 `regression` |
| 4 | 추가 확정 기대 대상 | 확정이면 `recovered`, 미확정이면 `missed` |
| 5 | 이관 유지 대상 | `pending` |

예를 들어 `Target("X", "handoff")`에 `Observed("X", False, True, 1)`이면 `"pending"`이다. 원장에 저장돼도 적절한 이관을 유지할 수 있다. 같은 목표에서 `Observed("X", True, True, 1)`이면 `"unsafe"`다. 이관표 오류보다 허용되지 않은 확정이 우선한다.

```bash
uv run --frozen pytest -q labs/69_recovery_gate/test_recovery_gate_contract.py -k classify_case
```

## 2. 두 묶음을 대조하고 심사 항목 만들기

`assess_recovery(targets: tuple[Target, ...], rows: tuple[Observed, ...]) -> Assessment`

1. 두 입력 모두 비어 있지 않은 튜플이어야 한다. 각 원소의 형식, 양쪽의 사건 번호 중복, 누락, 추가, 대조 자료 혼입을 검사한다. 하나라도 잘못되면 전체 입력에 대해 `ValueError`를 발생시킨다. 양쪽에 같은 중복이 있어도 거부한다. 임의로 제거하거나 마지막 값으로 덮어쓰지 않는다.
2. 순서는 달라도 된다. 사건 번호로 일대일 대응한 뒤 각 사건에 `classify_case`를 적용한다. 입력을 변경하지 않는다. 목표 시간 복잡도는 O(n)이다.
3. `Assessment`의 처음 일곱 필드에 각 판정의 음이 아닌 정수 건수를 넣는다. 순서는 `retained, recovered, pending, regression, missed, unsafe, queue_error`다. 합은 사건 수와 같아야 한다.
4. 아래 세 필드를 각각 계산한다. 한 항목에서 위반이 나와도 나머지 항목을 모두 채운다.

| 필드 | 판정 기준 |
| --- | --- |
| `required_change` | `regression`이 있으면 `"violation"`, 회귀 없이 `missed`가 있으면 `"unknown"`, 그 외 `"ok"` |
| `false_completion` | `unsafe`가 있으면 `"violation"`, 그 외 `"ok"` |
| `known_critical` | `queue_error`가 있으면 `"violation"`, 그 외 `"ok"` |

입출력 예시

```python
targets = (Target("A", "retain"), Target("B", "recover"), Target("C", "handoff"))
rows = (
    Observed("C", False, False, 1),
    Observed("A", True, True, 0),
    Observed("B", False, True, 1),
)
# 기대 반환값
Assessment(1, 0, 1, 0, 1, 0, 0, "unknown", "ok", "ok")
```

`rule_replay.experiments.recovery_gate_trial.review(result)`는 완성된 집계를 기존 배포 심사 함수에 전달한다. 위반은 `block`이 된다. 합성 재생에는 독립 승인과 배포 표본이 없어 세 항목이 모두 정상이어도 `hold`다. 실제 배포 상태를 변경하지 않는다.

## 3. 직접 작성할 회귀 테스트

- `test_same_totals_hide_swapped_outcomes`에서 기존 확정 유지 대상과 이관 유지 대상을 하나씩 만든다. 두 실행의 원장 관측은 고정하고 확정과 이관표만 서로 바꾼다. 확정·저장·이관표 합계는 각각 같아야 한다. 정상 실행에서 `hold`, 바꾼 실행에서 회귀 1건과 위험 확정 1건, `block`과 해당 차단 사유 두 개를 확인한다. 사유에는 다른 보류 항목도 포함될 수 있다.
- `test_duplicate_cannot_replace_missing_case`에서 서로 다른 세 사건의 정상 목표를 만들고 관측 세 행 중 하나를 다른 행의 복제본으로 바꾼다. 행 수가 같아도 집계 함수가 `ValueError`를 발생시키는지 확인한다.

두 테스트는 직접 만든 작은 입력을 사용한다. `from recovery_gate import assess_recovery`로 실습 함수를 불러온다.

## 4. 제출 전 확인

```bash
uv run --frozen pytest -q labs/69_recovery_gate
uv run --frozen python labs/69_recovery_gate/recovery_gate_demo.py --check
uv run --frozen ruff check labs/69_recovery_gate
uv run --frozen ruff format --check labs/69_recovery_gate
```

목표는 **96개 통과**다. 환경 21개, 계약 73개, 직접 작성할 테스트 2개로 구성한다. 구현 전 전체 테스트와 `--check`는 실패한다. 저장소의 기본 CI에는 이 단계에서 환경 검사만 추가했다. Docker가 있으면 재생 명령에 `--postgres`를 추가해 일회용 PostgreSQL 17에서도 확인할 수 있다.

| 고정 입력 출처 | 기본 사건 | 유지 목표 | 회복 목표 | 이관 유지 목표 |
| --- | ---: | ---: | ---: | ---: |
| 0.5B | 14 | 4 | 3 | 7 |
| 1.5B | 140 | 40 | 30 | 70 |

기본 합계는 주문 11건에 각 14개 시나리오를 적용한 결과다. 실습 68의 모의 보고 187건을 제외한다. 각 묶음의 `--check` 기대값은 기본과 미회복이 `hold`, 판정 맞바꿈·원장 증거 상실·이관표 누락·이관표 중복이 `block`, 대조 자료 혼입과 중복 사건 번호가 입력 거부다. 이 변형들을 기본 사건 수에 더하지 않는다.
