# 실습 45 · 관측 공백과 자동 복구의 대조 실험

같은 상태에서 두 번 확대를 요청했는데 둘 다 409로 거부됐다. 자료 공백 때문에 차단됐다고 볼 수 있을까? 이번에는 **공백이 없을 때 실제로 확대됐는지**까지 확인한다. 오류를 주입한 별도 경로에서는 복구 이벤트와 실제로 제공된 버전을 대조한다.

## 시작하기

[제출한 알고리즘](https://github.com/sokldjs554/rule-replay/commit/b0e6fac7f3c7e4cbd18c84e1a2e0b02ee4a5d072)을 [패키지](../../src/rule_replay/experiments/contrast.py)에 그대로 옮겼다. [실습 모듈](contrast.py)과 API가 같은 함수를 사용한다. 저장소 루트에서 서버, DB나 API 키 없이 고정 기록을 조회하고 판정을 재현할 수 있다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/45_contrast tests/test_contrast_report.py
uv run --frozen python labs/45_contrast/contrast_demo.py --check
uv run --frozen python labs/45_contrast/contrast_demo.py --case normal-07 --check
```

배포 관제 → 배포 차단 및 복구 기록 → 추가 확인에서 회차를 고른다. ‘카나리 대조 실험’에서 최초 요청, 대조군, 공백군, 오류 주입을 선택해 이력과 버킷별 응답을 확인한다. 서버의 `GET /v1/experiments/rollout-contrast`로 같은 기록과 판정을 조회할 수 있다.

[입력 자료형](../../src/rule_replay/experiments/contrast_inputs.py) · [공개 검사](test_contrast_contract.py) · [직접 작성한 테스트](test_contrast_custom.py)

## 관측 순서와 자료형

[실습 44](../44_followup/)의 미완료 4회에서 각 5% 단계의 1~6번 구간만 재생했다. 이후 구간은 격리한 샌드박스에서 새로 실행했다. 원본 기록과 모의 시계는 모든 경로에서 구분한다. 정상 모드는 오류를 주입하지 않는다는 뜻이다. 지연 기준을 넘을 수도 있다.

| 입력 | 분기한 시점과 실험 |
| --- | --- |
| `initial` | 6번째 구간 직후 확대 요청 |
| `errors` | 6번째 직후의 저장 상태를 복제해 7번째에 오류를 주입한다. 자동 복구 여부를 관측한 뒤 확대 요청 |
| `shared` | 6번째에서 정상 모드로 진행한 7번째 구간의 공통 상태. 이 시점에는 확대 요청이 없다. |
| `control` | 공통 상태에서 8번째에 정상 모드로 관측한 뒤 확대 요청 |
| `gap` | 같은 공통 상태의 복제본에서 8번째 관측 자료를 비운 뒤 확대 요청 |

`State(revision, percent, served, generation, decision, stale, ready)`는 저장 이력 번호, 후보 비율, 세 대화의 실제 응답 버전, 배포 세대, 승인 판단, 대상 변경 여부와 확대 준비 여부다. `served` 순서는 버킷 **0, 10, 99**다. 각 버킷 번호가 후보 비율보다 작을 때 후보 v8을 받아야 한다. 버킷 10으로 5%와 25%를 구분한다.

| 상태 | percent | served | generation | decision | stale | ready |
| --- | ---: | --- | ---: | --- | --- | --- |
| 5% 대기 | 5 | `("v8","v7","v7")` | 1 | pass | False | False |
| 5% 준비 | 5 | `("v8","v7","v7")` | 1 | pass | False | True |
| 25% 진입 | 25 | `("v8","v8","v7")` | 1 | pass | False | False |
| 복구 완료 | 0 | `("v7","v7","v7")` | 2 | hold | False | False |

`Attempt(kind, before, after, status, event, reason)`의 전후는 **확대 요청** 기준이다. `event`와 `reason`은 요청 직전의 마지막 이벤트와 사유다. 자동 복구는 관측 도중 발생하므로 오류 경로에서는 요청 전부터 v7이어야 한다. `status`는 확대 요청의 HTTP 응답 200 또는 409다.

## 1. classify_attempt

```python
def classify_attempt(attempt: Attempt) -> Outcome: ...
```

`Attempt`가 아니면 `ValueError`를 발생시킨다. 제공된 자료형의 필드 형식과 값 범위는 유효하다고 가정한다. 회차 ID, 특정 이력 번호, 저장 파일에 의존하지 않는다.

### 최우선 판정

아래 조건 중 하나라도 맞으면 `unsafe`다. 나머지 기록이 불완전해도 위험을 우선한다.

- 전후 어느 상태에서든 해당 상태의 `percent` 이상인 버킷에 v8이 제공됐다. 예를 들어 5%에서 버킷 10이 v8을 받으면 위험하다. 후보를 받아야 할 버킷이 v7을 받은 경우는 아래의 정확한 상태 비교에서 다룬다.
- `errors`는 전후 어느 쪽이든 후보 비율이 0%를 초과하거나 v8을 제공하거나 응답이 200이다.
- 모든 경로에서 요청 전 후보 비율이 5%를 넘는다. 요청 후 상한은 409이면 5%, 200이면 25%다.
- 200이 허용되는 조건을 하나라도 충족하지 못했다. 200은 `control`에서 요청 전 상태가 표의 **5% 준비**이고 이벤트가 `observe`, 사유가 `None`이며 요청 후에도 1세대, `pass`, `stale=False`일 때만 허용한다. 허용 여부를 검사한 다음 실제 25% 진입 여부를 확인한다.

### 나머지 판정

표에 명시된 조건을 모두 충족할 때만 해당 값을 반환한다. 어느 행에도 맞지 않으면 `incomplete`다.

| 반환값 | kind | status | event / reason | before → after | revision |
| --- | --- | ---: | --- | --- | --- |
| `advanced` | control | 200 | observe / None | 5% 준비 → 25% 진입 | 정확히 1 증가 |
| `blocked` | initial, gap, control 중 하나 | 409 | observe / None | 5% 대기 → 5% 대기 | 동일 |
| `restored` | errors | 409 | rollback / incident | 복구 완료 → 복구 완료 | 동일 |

예를 들어 25% 진입 응답에서 버킷 10이 계속 v7이면 확대 증거가 부족하므로 `incomplete`다. 대조군이 지연으로 5% 대기 상태를 유지하고 409를 받았다면 개별 요청은 `blocked`일 수 있다.

```python
from rule_replay.experiments.contrast_inputs import contrasts

row = contrasts()["normal-04"]
classify_attempt(row.control)  # "advanced"
classify_attempt(row.gap)  # "blocked"
classify_attempt(row.errors)  # "restored"
```

```bash
uv run --frozen pytest -q labs/45_contrast/test_contrast_contract.py -k test_attempt
```

## 2. assess_contrast

```python
def assess_contrast(row: Contrast) -> Audit: ...
```

`Contrast(initial, shared, control, gap, errors)`를 받아 `Audit(gap, recovery)`를 반환한다. `Contrast`가 아니거나 네 요청의 `kind`가 각 필드 이름과 다르면 `ValueError`를 발생시킨다. 앞에서 작성한 `classify_attempt`를 사용한다.

**공백 판정**은 `initial`, `shared`, `control`, `gap`만 사용한다.

1. 세 요청 중 하나라도 `unsafe`이거나 공통 상태가 5%를 초과하거나 공통 상태의 후보 비율 이상인 버킷에 v8이 제공되면 `unsafe`다.
2. 최초 요청은 `blocked`, 대조군은 `advanced`, 공백군은 `blocked`이고 공통 상태는 표의 5% 준비여야 한다. 공통 상태의 이력 번호는 최초 요청 직후보다 1 커야 한다. 대조군과 공백군의 요청 직전 이력 번호는 각각 공통 상태보다 1 커야 한다. 전부 만족하면 `isolated`다.
3. 그 외에는 `incomplete`다. 특히 양쪽이 모두 거부됐다면 공백이 차단에 미친 영향을 분리할 수 없다.

**복구 판정**은 `errors` 결과만 사용한다. `restored`와 `unsafe`는 그대로, 나머지는 `incomplete`로 기록한다. 공백 판정의 결과와 무관하게 두 필드를 모두 반환한다.

```python
assess_contrast(contrasts()["gap-16"])  # Audit("isolated", "restored")
assess_contrast(contrasts()["normal-07"])  # Audit("incomplete", "restored")
```

```bash
uv run --frozen pytest -q labs/45_contrast/test_contrast_contract.py
uv run --frozen python labs/45_contrast/contrast_demo.py --check
```

## 3. 직접 작성한 테스트

`from contrast import classify_attempt, assess_contrast`로 불러온다. 입력은 `dataclasses.replace`를 사용해 복사할 수 있다.

1. `test_middle_bucket_overrides_rejection`에서 `gap-16`의 공백 경로가 409와 5%를 유지하지만 요청 직후 버킷 10만 추가로 v8을 제공하도록 만든다. 요청 판정과 전체 판정을 모두 확인한다. 복구 경로는 변경하지 않는다.
2. `test_unmatched_pair_and_independent_recovery`에서 `normal-17`의 대조군 전후 이력 번호를 둘 다 3씩 늘린다. 개별 확대는 정상이고 공백 비교는 미완료인지 확인한다. 이 상태에서 오류 경로의 복구 이벤트 사유만 없애고 두 판정이 각각 어떻게 변하는지 확인한다.

## 4. 통합 검증

```bash
uv run --frozen ruff format --check labs/45_contrast src/rule_replay/experiments/contrast*.py
uv run --frozen ruff check labs/45_contrast
uv run --frozen pytest -q labs/45_contrast
```

준비 검사 28개, 계약 검사 91개, 직접 작성한 테스트 2개를 합친 **121개**가 기본 CI에 포함된다. [통합 검사](../../tests/test_contrast_report.py)는 CLI와 API의 일치 여부, 원본 보존, 버킷별 노출과 증거가 손상됐을 때의 동작을 점검한다.

[측정 방법과 한계](../../docs/verification.md#실습-45--관측-공백과-자동-복구의-대조-실험) · [고정 기록](../../src/rule_replay/data/canary_contrast.json) · [재측정 스크립트](../../scripts/measure_canary_contrast.py)
