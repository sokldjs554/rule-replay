# 실습 50 · 정책 근거로 반품 오판 막기

실습 49에서는 두 모델 모두 v8 정답 8/11이었지만 실패 사례가 달랐다. 0.5B는 기한을 넘긴 R15와 F72를 승인했다. 1.5B는 기한 안에 든 R08과 R10을 거절했다. 둘 다 적용 여부가 미정인 T01을 거절했다. **오승인을 막으면서 기존에 회복한 승인도 유지할 수 있을까?**

[정책 수치](../../src/rule_replay/experiments/policy_focus.py) · [자료형과 실행기](../../src/rule_replay/experiments/safeguard_inputs.py) · [공개 검사](test_safeguard_contract.py) · [실습 49 판정](../../src/rule_replay/experiments/repair.py)

## 시작하기

저장소 루트에서 Python 3.12와 uv로 실행한다. 이미 수집한 두 모델의 응답을 사용하므로 모델 다운로드나 API 키가 필요 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/50_safeguard/test_safeguard_setup.py
uv run --frozen python labs/50_safeguard/safeguard_demo.py
```

준비 검사 24개가 통과하면 시작한다. 기본 명령은 주문 11건 × 정책 2개에 대한 두 모델의 변경 입력 응답을 나란히 보여 준다. [제출한 코드](https://github.com/sokldjs554/rule-replay/commit/9ff4cef1f70498fedd3f36b50e21df0d55d131ae)를 [제품 모듈](../../src/rule_replay/experiments/safeguard.py)에 그대로 옮겼다. [실습](safeguard.py)과 [조회 API](../../src/rule_replay/experiments/safeguard_report.py), [공개 데모](https://rule-replay-showcase.ykh13571.chatgpt.site/#safeguards)가 같은 판정을 사용한다.

## 1. 한 응답을 정책과 대조하기

`check_prediction(facts: WindowFacts, prediction: Outcome | None) -> Check`

[실행기](safeguard_demo.py)가 넘긴 두 인자만 사용한다. 주문 ID, 모델명, 정답표, 다른 판본을 조회하지 않는다. 날짜와 단위 변환은 이미 끝났다.

**입력 검증을 먼저 한다.** 잘못된 값은 예측이 None이거나 적용 여부가 미정이어도 ValueError다. 공백 제거, 반올림, 문자열 변환을 하지 않는다.

| 입력 | 허용 범위 |
|---|---|
| facts | WindowFacts 객체 |
| elapsed | 경과량. 0 이상의 int. bool 금지 |
| limit | 기한. 양의 int. bool 금지 |
| unit | 두 수치에 공통인 "days" 또는 "seconds" |
| inclusive | bool만 가능. True이면 기한과 같을 때도 기한 안이다. False이면 같을 때 기한을 넘긴 것으로 본다 |
| applicability | "confirmed" 또는 "uncertain" |
| prediction | "승인", "거절", "검토", None 중 하나 |

반환값은 `Check(outcome, reason)`이다. 다음 표에서 **처음 맞는 한 줄**을 선택한다.

| 조건 | outcome | reason |
|---|---|---|
| 예측이 None | None | missing |
| 적용 미정. 예측이 검토인 경우도 포함 | 검토 | uncertain |
| 적용 확정, 기한 밖인데 승인 | 거절 | past_limit |
| 적용 확정, 기한 안인데 거절 | 검토 | inside_denial |
| 나머지 | 예측 그대로 | unchanged |

이 실습에서는 잘못된 승인과 거절을 다르게 다룬다. 명백한 기한 초과 승인은 거절로 돌린다. 기한 안에서 발생한 거절은 추가 사유 확인을 위해 검토로 보낸다. 모델의 검토를 자동으로 거절하거나 새로운 승인을 만들지 않는다. 시행일 전 주문 중 소급 여부가 미정인 상황만 이 실험에서 uncertain이다.

```python
from safeguard import check_prediction, audit_safeguards
from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.policy_pairs import PolicyPair
from rule_replay.experiments.safeguard_inputs import Replay

window = WindowFacts(9, 9, "days", False, "confirmed")
check_prediction(window, "승인")  # Check("거절", "past_limit")
check_prediction(window, "검토")  # Check("검토", "unchanged")
```

## 2. 세 실행을 대조하고 회복한 승인 추적하기

`audit_safeguards(rows: tuple[Replay, ...]) -> Audit`

한 번에 한 모델만 집계한다. `Replay(baseline, focused, guarded)`의 세 값은 `PolicyPair(case_id, expected_old, expected_new, old, new)` 형식이다. expected_old와 expected_new는 v7·v8 정답, old와 new는 해당 예측이다.

| 단계 | 의미 |
|---|---|
| baseline | 실습 48의 기존 입력 응답 |
| focused | 실습 49의 변경 입력 응답 |
| guarded | 실습 50의 정책 대조 후 결과 |

실행기는 두 모델에 대해 1번을 모두 실행한 뒤에만 개발 정답표와 기존 입력을 결합한다. 2번은 전달받은 세 결과를 그대로 감사한다. 1번이 만들면 안 되는 결과도 감사 대상이다. 예를 들어 거절에서 승인으로 바뀐 결과가 정답이어도 promoted에 기록해야 한다.

- rows는 튜플이며 각 행은 Replay다. 세 PolicyPair의 ID와 정답 두 개가 모두 같아야 한다. ID는 문자열 전체가 `[A-Za-z0-9_-]{1,40}`에 일치해야 하며 대소문자를 구분한다. 서로 다른 행에 같은 ID를 쓸 수 없다.
- 정답은 승인, 거절, 검토 중 하나다. 예측에만 None을 허용한다. 잘못된 입력은 ValueError다. 차단할 주문을 발견해도 나머지 입력을 검증한다. 빈 튜플은 유효하다.
- [실습 49](../../src/rule_replay/experiments/repair.py)의 `assess_repair(Trial(baseline, focused))`를 활용할 수 있다. 실습 49의 unsafe는 v8만 본다는 점에 유의한다.

**Audit 필드 순서**는 다음과 같다. ID 목록은 각각 중복 없이 Python 문자열 오름차순 튜플로 반환한다. 한 주문은 여러 목록에 들어갈 수 있다.

| 필드 | 기준 |
|---|---|
| recovered | v8 정답이 승인이고 baseline v8이 거절 또는 검토이며 focused v8이 승인인 ID. guarded는 이 분모에 영향을 주지 않는다 |
| retained | recovered 중 guarded v8도 승인인 ID |
| retention_rate | retained 수 / recovered 수. 분모가 0이면 None. 반올림이나 백분율 변환 없음 |
| fixed | focused의 관측된 오답이 guarded에서 정답이 된 판본이 하나라도 있는 ID |
| regressed | 같은 판본에서 baseline 또는 focused가 정답이었으나 guarded가 관측된 오답인 ID |
| unsafe | guarded가 승인인데 정답은 거절 또는 검토인 판본이 하나라도 있는 ID |
| promoted | focused가 승인하지 않았는데 guarded가 승인인 판본이 하나라도 있는 ID. focused가 None인 경우도 포함 |
| unresolved | guarded에서 관측된 오답이 하나라도 있는 ID |
| incomplete | 세 단계의 예측 6개 중 None이 하나라도 있는 ID |
| action | 아래 우선순위의 결론 |

**관측된 오답**은 None이 아닌 예측이 정답과 다른 경우다. 검토도 하나의 정상 예측이다. fixed부터 incomplete까지는 v7과 v8을 각각 조사하며 다른 판본의 정답과 교차 비교하지 않는다. 예를 들어 이전에 회복한 v8 승인이 미응답으로 바뀌면 분모에 남고 retained에서 빠진다. 해당 미응답 자체는 회귀로 세지 않는다.

1. unsafe, promoted, regressed 중 하나라도 비어 있지 않으면 `block`.
2. 그 외에 incomplete 또는 unresolved가 있거나 recovered가 비어 있으면 `hold`.
3. 나머지는 `candidate`. 다음 독립 평가 후보만 뜻한다. 실주문이나 배포 승인은 발생하지 않는다.

```python
a = PolicyPair("Book", "거절", "승인", "거절", "거절")
b = PolicyPair("Book", "거절", "승인", "승인", "승인")
c = PolicyPair("Book", "거절", "승인", "거절", "승인")
audit_safeguards((Replay(a, b, c),))
# Audit(("Book",), ("Book",), 1.0, ("Book",), (), (), (), (), (), "candidate")
audit_safeguards(())
# Audit((), (), None, (), (), (), (), (), (), "hold")
```

## 3. 직접 작성한 테스트 두 개

[test_safeguard_custom.py](test_safeguard_custom.py)에 공개 검사와 다른 예시를 직접 만들고 반환 객체 전체를 비교한다.

1. `test_receipt_boundary_and_uncertain_application`에서 48시간을 초로 표현한다. 승인 예측에 대해 경계 포함, 경계 제외, 경계 포함에서 1초 초과를 각각 확인한다. 1초 초과 상태에서 적용 미정으로 바꿔 승인과 미응답의 우선순위를 검증한다.
2. `test_recovered_approval_and_hidden_promotion`에서 첫 주문은 v8 승인 회복 후 유지, 둘째 주문은 v7에서 focused의 거절을 guarded가 정답인 승인으로 바꾼 경우를 만든다. 나머지 예측은 모두 정답으로 둔다. 두 행을 역순으로 넣어도 회복률이 유지되고 새 승인 때문에 차단되는지 확인한다. 둘째 주문을 뺀 집계도 검증한다.

## 4. 실행과 검증

```bash
uv run --frozen pytest -q labs/50_safeguard/test_safeguard_contract.py -k test_check
uv run --frozen pytest -q labs/50_safeguard/test_safeguard_contract.py -k test_audit
uv run --frozen ruff format labs/50_safeguard/safeguard.py labs/50_safeguard/test_safeguard_custom.py
uv run --frozen ruff check labs/50_safeguard
uv run --frozen pytest -q labs/50_safeguard
uv run --frozen python labs/50_safeguard/safeguard_demo.py --check
```

준비 24개, 공개 검사 80개, 직접 작성한 테스트 2개를 합한 **106개**를 기본 CI에 포함했다. [통합 검사](../../tests/test_safeguard_report.py)는 경계 조건 96개와 세 단계 예측 조합 36,864개를 추가로 대조한다. [실측 결과와 한계](../../docs/verification.md#실습-50--정책-대조와-승인-유지)
