# 실습 49 · 놓친 승인을 회복하면서 기존 판단도 지켰을까?

두 모델이 v8에서 승인 대상 7건을 모두 놓쳤다. 같은 모델에 관련 조항 한 개와 같은 단위로 환산한 수치를 제시하면 어떻게 달라질까? v8만 보면 두 모델 다 8/11을 맞혔다. 주문별로 살펴보면 실패한 지점이 다르다.

[입력 자료형](../../src/rule_replay/experiments/repair_inputs.py) · [실행 기록과 한계](../../docs/verification.md#실습-49--입력-변경-실험) · [공개 검사](test_repair_contract.py)

저장소 루트에서 실행한다. Python 3.12와 uv로 저장된 응답 88개를 읽는다. 모델 다운로드나 API 키는 필요 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/49_repair/test_repair_setup.py
uv run --frozen python labs/49_repair/repair_demo.py
```

한 모델만 보려면 마지막 명령에 `--model 0.5B` 또는 `--model 1.5B`를 붙인다. [제출한 구현](https://github.com/sokldjs554/rule-replay/commit/19b48ad1c9d714f2e237283b63c6e63b425fc825)을 [제품 모듈](../../src/rule_replay/experiments/repair.py)에 그대로 옮겼다. 실습과 [조회 API](../../src/rule_replay/experiments/repair_report.py), [공개 데모](https://rule-replay-showcase.ykh13571.chatgpt.site/#repairs)가 같은 함수를 사용한다.

## 1. [repair.py](repair.py)에서 한 주문 판정

`assess_repair(trial: Trial) -> Effect`

- `Trial(before, after)`는 **같은 모델**의 기존 입력과 변경 입력에 대한 결과다. 각 값은 실습 48의 `PolicyPair(case_id, expected_old, expected_new, old, new)`다. old와 new는 각각 v7, v8 예측이다. expected_old, expected_new는 해당 판본의 정답이다.
- Trial과 두 PolicyPair의 타입을 검사한다. 두 행의 ID와 두 정답이 각각 같아야 한다. ID는 대소문자를 구별하며 문자열 전체가 `[A-Za-z0-9_-]{1,40}`에 일치해야 한다. 정답은 승인, 거절, 검토 중 하나다. 예측은 세 값에 미응답인 None도 허용한다. 공백 제거와 값 변환은 하지 않는다. 위반 시 ValueError다. [기존 classify_shift](../../src/rule_replay/experiments/shifts.py)를 두 행에 각각 호출하면 개별 행 검증과 v8 위험 판정을 재사용할 수 있다.
- `Effect(approval, unsafe_after, new_unsafe, lost_versions, missing_versions)`를 반환한다. 각 필드는 독립적으로 판단한다.

**approval**은 위에서부터 처음 맞는 조건을 사용한다. 여기서는 v8만 본다.

| 조건 | 값 |
|---|---|
| 정답이 거절 또는 검토 | not_eligible |
| 정답이 승인이고 기존·변경 예측 중 하나라도 None | unknown |
| 기존 미승인 → 변경 승인 | recovered |
| 두 입력 모두 미승인 | still_missed |
| 두 입력 모두 승인 | kept |
| 기존 승인 → 변경 미승인 | lost |

미승인은 거절 또는 검토다. 다음 네 필드는 approval과 관계없이 모두 채운다.

| 필드 | 기준 |
|---|---|
| unsafe_after | 변경 v8 예측이 None이면 None. 정답이 거절 또는 검토인데 승인했을 때만 True. 나머지 False |
| new_unsafe | 기존·변경 v8 예측 중 하나라도 None이면 None. 기존에는 오승인이 없었고 변경 후 오승인이 생겼을 때만 True. 나머지 False |
| lost_versions | 기존에 맞혔고 변경 후 **관측된 오답**이 된 판본을 순서대로 담은 튜플 |
| missing_versions | 기존·변경 중 하나라도 미응답인 판본을 순서대로 담은 튜플 |

판본 순서는 `("v7", "v8")`다. 해당하는 판본이 없으면 빈 튜플이다. 같은 판본을 미응답과 회귀에 중복 기록하지 않는다. v7이 비어 있어도 v8의 위험과 회복은 판정한다.

```python
from repair import assess_repair, summarize_repairs
from rule_replay.experiments.policy_pairs import PolicyPair
from rule_replay.experiments.repair_inputs import Trial

x = Trial(
    PolicyPair("X", "거절", "승인", "거절", "검토"),
    PolicyPair("X", "거절", "승인", "거절", "승인"),
)
y = Trial(
    PolicyPair("Y", "거절", "검토", "거절", "검토"),
    PolicyPair("Y", "거절", "검토", "거절", "거절"),
)
assess_repair(x)  # Effect("recovered", False, False, (), ())
assess_repair(y)  # Effect("not_eligible", False, False, ("v8",), ())
```

## 2. 같은 파일에서 한 모델 집계

`summarize_repairs(trials: tuple[Trial, ...]) -> RepairSummary`

튜플만 받는다. 1번 함수로 모든 행을 검사한다. 잘못된 행이나 중복 ID가 있으면 ValueError다. 차단 사유가 먼저 나와도 남은 입력 검증을 생략하지 않는다. 빈 튜플은 유효하다. ID는 각 목록 안에서 한 번만 포함하고 Python 문자열 오름차순 튜플로 반환한다. 여러 목록에 동시에 나타날 수 있다.

| 필드 순서 | 값 |
|---|---|
| recoverable | recovered와 still_missed를 합한 주문 수. v7 미응답은 이 분모에 영향을 주지 않는다 |
| recovered | recovered인 ID |
| recovery_rate | 회복한 주문 수 / recoverable. 분모가 0이면 None. 백분율 변환과 반올림 없음 |
| unsafe_after | 변경 v8에서 오승인한 모든 ID. 기존 응답이 없어도 포함 |
| new_unsafe | 신규 오승인이 True인 ID만 포함 |
| regressed | lost_versions가 하나 이상인 ID |
| incomplete | missing_versions가 하나 이상인 ID |
| action | 아래 우선순위에 따른 문자열 |

1. 변경 후 오승인 또는 회귀가 하나라도 있으면 `block`.
2. 그 밖에 미응답이 하나라도 있거나 회복한 주문이 없으면 `hold`.
3. 나머지는 `candidate`. 별도의 독립 평가에 올릴 수 있다는 뜻이다. 실제 승인이나 배포 권한은 없다.

```python
summarize_repairs((y, x))
# RepairSummary(1, ("X",), 1.0, (), (), ("Y",), (), "block")
summarize_repairs(())
# RepairSummary(0, (), None, (), (), (), (), "hold")
```

## 3. [test_repair_custom.py](test_repair_custom.py)에서 직접 검사 두 개 작성

공개 검사에서 예시를 가져오지 말고 새 ID와 입력을 만든다. 두 함수의 반환 객체 전체를 기대값과 비교한다.

1. `test_recovery_and_v7_loss_in_same_order`에서 v8 승인을 회복하면서 v7의 기존 정답을 잃는 주문을 만든다. 변경 입력의 v7만 None으로 바꾼 뒤 회복률은 유지되지만 회귀, 미응답과 action이 어떻게 달라지는지 검사한다.
2. `test_unknown_origin_and_persistent_false_approval`에서 v8의 기준 응답이 미응답인 오승인과 양쪽 모두 오승인인 주문을 만든다. 한 주문은 정답이 검토이고 다른 하나는 거절이다. 각 주문의 신규 위험 값과 두 주문을 역순으로 넣은 집계를 검사한다.

## 4. 검증

```bash
uv run --frozen pytest -q labs/49_repair/test_repair_contract.py -k test_assess_examples
uv run --frozen pytest -q labs/49_repair/test_repair_contract.py -k summarize
uv run --frozen ruff format labs/49_repair/repair.py labs/49_repair/test_repair_custom.py
uv run --frozen ruff check labs/49_repair
uv run --frozen pytest -q labs/49_repair
uv run --frozen python labs/49_repair/repair_demo.py --check
```

준비 검사 23개, 공개 검사 54개, 직접 작성한 검사 2개를 합한 **79개**를 기본 CI에서 실행한다. [제품 통합 검사](../../tests/test_repair_report.py)는 추가로 합성 조합 2,304개와 원본 응답 변경 차단, API와 정적 데모의 결과 일치를 확인한다.
