# 실습 29 · 고위험 배포의 표본 검증

같은 주문을 300번 재실행하면 독립 표본이 300건 생길까? 실습 28의 단측 상한은 **독립 표본 수**에 적용한다. 이번에는 같은 주문군의 반복과 여러 용도로 사용된 사례를 구분하고, 위반이나 미확인이 있으면 상한으로 이를 덮지 못하게 한다.

## 시작

저장소 루트에서 실행한다. 데모는 임시 메모리 DB에 합성 반품 사례를 넣어 기존 배포 검증을 실행한다. 서버, API 키와 실제 주문 데이터는 필요 없다.

```bash
git switch main
git pull --ff-only origin main
git switch -c practice/sampling-29
uv sync --frozen
uv run --frozen pytest -q labs/29_sampling/test_sampling_setup.py
uv run --frozen python labs/29_sampling/sampling_demo.py
```

환경 검사 4개가 통과한다. 기본 데모는 각각 합성 반품 11건을 실행하고 R10의 결과를 출력한다.

| 실행 조건 | R10 | 출처 | 구현 후 표본 판정 |
|---|---|---|---|
| none | clear | development | hold |
| unavailable | unknown | development | hold |
| missing | violation | development | block |

현재 서버는 합성 사례와 동결 평가 집계만 보유하므로 고위험 기준에서 표본 충족을 인정하지 않는다. 실습의 가상 독립 표본은 로컬 계산용이다. 클라이언트가 운영 표본을 자가 인증할 수 없다.

## 직접 작성할 두 파일

[sampling_stats.py](sampling_stats.py)의 두 함수와 [test_sampling_custom.py](test_sampling_custom.py)의 테스트 두 개를 작성한다. 필요한 import는 직접 추가한다. 입력, 출력 클래스와 제공 테스트, 데모는 유지한다.

### 1. summarize(rows)

입력은 `tuple[Trial, ...]`이고 각 행은 `Trial(id, family, source, outcome)`이다. 각 행은 한 실행이며 여러 실행이 같은 주문군에 속할 수 있다.

- id와 family는 비어 있지 않고 양끝에 공백이 없는 문자열이다. 대소문자를 구분한다. id는 전체에서 유일해야 한다. family의 반복은 허용한다.
- source는 development, calibration, locked, independent 중 하나다. outcome은 clear, unknown, violation 중 하나다.
- 잘못된 값은 `ValueError`로 처리한다. 앞선 행에 위반이 있어도 뒤의 잘못된 입력을 무시하지 않는다.
- 빈 튜플은 유효하며 모든 집계는 0이다.

출력은 `Counts(families, independent, violations, unknown)`이다.

| 필드 | 집계 기준 |
|---|---|
| families | 서로 다른 family 수 |
| independent | 그 주문군의 **모든** 행이 independent인 주문군 수. 결과가 unknown 또는 violation이어도 출처 집계에는 포함한다. |
| violations | 출처와 관계없이 하나라도 violation이 있는 주문군 수 |
| unknown | violation이 없고 하나라도 unknown인 주문군 수 |

동일 주문군의 판정 우선순위는 violation → unknown → clear다. 출처와 결과는 별개다. 개발, 보정, 잠금에 쓰인 주문군은 표본 수를 늘리지 않지만, 거기서 발견된 위반이나 미확인도 배포 판단에 반영한다.

예를 들어 아래 입력에서 X는 독립 표본으로 인정할 수 없고, 위반과 미확인이 함께 있어 위반으로 한 번만 센다.

```python
rows = (
    Trial("a", "X", "independent", "unknown"),
    Trial("b", "X", "locked", "violation"),
    Trial("c", "Y", "independent", "clear"),
)
```

기대 출력은 `Counts(2, 1, 1, 0)`이다.

### 2. assess(rows)

위 집계와 [실습 28의 zero_event_bound](../../src/rule_replay/experiments/inference_stats.py)를 사용한다. 결과는 `Assessment(counts, status, upper)`다. 잘못된 입력은 summarize와 동일하게 처리한다.

| 먼저 일치하는 조건 | status | upper |
|---|---|---|
| 위반 주문군이 하나 이상 | block | None |
| 미확인 주문군이 하나 이상 또는 독립 표본 0개 | hold | None |
| 위반과 미확인이 없고 단측 95% 상한이 1% 미만 | sufficient | 계산된 비율 |
| 그 외 | hold | 계산된 비율 |

상한은 반올림 전 0~1 범위의 값이다. 실습 입력은 독립 표본 100만 개 이하로 한정한다. `sufficient`는 표본 조건만 충족한다는 뜻이다. 별도의 검토와 버전 검증 없이 배포를 승인하지 않는다.

- 첫 예시의 출력은 `Assessment(Counts(2, 1, 1, 0), "block", None)`이다.
- 독립 주문군 298개가 모두 clear면 hold이고 상한은 약 0.01000243243768이다.
- 독립 주문군 299개가 모두 clear면 sufficient이고 상한은 약 0.00996914679290이다.
- 위 299개 외에 별도의 개발 주문군에서 미확인이 발생하면 hold이며 상한은 None이다.

### 3. 직접 작성할 테스트

1. 한 주문군에 clear, unknown, violation을 각각 다른 id로 넣는다. 순서를 뒤집어도 집계와 차단 판정이 같으며 위반은 한 번만 세는지 확인한다.
2. `sampling_demo.hypothetical(299)`에 원래 있는 주문군 하나를 골라 새로운 id로 calibration 행을 추가한다. 추가 전후의 독립 표본 수, 상한과 상태를 확인한다. 전체 주문군 수는 같아야 한다.

## 검증과 제출

```bash
uv run --frozen pytest -q labs/29_sampling
uv run --frozen python labs/29_sampling/sampling_demo.py --score
uv run --frozen ruff check labs/29_sampling
uv run --frozen ruff format --check labs/29_sampling
```

작성 전에는 환경 검사 4개 통과와 미구현 51개 실패가 정상이다. 완성 후 목표는 환경 검사 4개, 제공 테스트 49개, 직접 작성한 테스트 2개로 **55개 통과**다. 제출 전까지 기본 CI에는 실습 환경 검사만 포함한다.

```bash
git add labs/29_sampling/sampling_stats.py labs/29_sampling/test_sampling_custom.py
git diff --cached --stat
git commit -m "Assess high-risk release samples by family and provenance"
git push -u origin practice/sampling-29
```
