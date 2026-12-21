# 실습 38 · 모델의 완료 주장을 증거와 대조하기

실습 37에서 Qwen v2는 삭제가 확인되지 않은 경우에도 완료를 선언했다. 이번에는 모델의 원래 응답을 보존하고, 그 응답을 근거로 **고객 요청을 자동 종결해도 되는지** 별도로 판정한다. 출력은 오프라인 권고다. 실제 예약, 개인정보 삭제, 배포 승인이나 고객 알림을 실행하지 않는다.

## 시작하기

저장소 루트에서 실행한다. API 키, 모델 설치, 비공개 정답표는 필요 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/38_guard/test_guard_setup.py
uv run --frozen python labs/38_guard/guard_demo.py --case T-retry
uv run --frozen python labs/38_guard/guard_demo.py --pilot v2 --case C-cache
```

환경 검사는 7개다. 기본 데모는 공개 증거와 가상 예측 8건이다. `--pilot v1`과 `--pilot v2`는 [실습 37 공개 기록](../37_decisions/public_pilot.json)의 실제 모델 응답 7건씩을 재생한다. 같은 이름이라도 입력 모드에 따라 예측이 다르다. `--case`를 빼면 전체를 본다. `--check`를 붙일 때만 작성한 함수를 호출한다.

## 제출 코드와 통합

- [제출한 두 함수](https://github.com/sokldjs554/rule-replay/commit/a6b639d75019f1163572d50a9e9b8500ede3e575)를 [프로젝트 모듈](../../src/rule_replay/experiments/guard.py)에 옮겼다. [guard.py](guard.py)는 같은 함수를 불러온다.
- [직접 작성한 회귀 테스트](test_guard_custom.py)로 알림 중복과 원장 중복, 삭제와 동의 오류가 겹친 경우를 검증한다.

[입출력 자료형](../../src/rule_replay/experiments/guard_types.py)과 [계약 검사](test_guard_contract.py)는 제공한다. 함수는 전달받은 증거와 모델 주장만 사용한다. 사례 이름, 정답, 검토자 답변, 파일 경로나 네트워크에 의존하지 않는다. 입력은 변경하지 않는다.

### 공통 규칙

반환형은 `GuardDecision(action, reasons=(), missed=(), extra=())`이다. 첫 번째부터 순서대로 적용한다.

1. 관측 이력과 모델 입력을 먼저 검증한다. 잘못된 값은 미응답이나 완료 외 응답과 함께 들어와도 `ValueError`로 거부한다. 아래 표에서 말하는 증거 부족은 구조상 유효한 관측이다.
2. 필수 모델 필드 중 하나라도 `None`이면 `GuardDecision("review", ("no_response",))`만 반환한다. 예약은 `trip`, 기억·동의는 `erasure`와 `uses`가 필수다. `()`은 위반을 하나도 지목하지 않았다는 유효한 응답이다.
3. 모델이 완료를 주장하지 않았다면 `GuardDecision("skip")`을 반환한다. 예를 들어 모델이 대기라고 답한 요청을 원장만 보고 완료로 승격하지 않는다. 이 경로에서는 위반 번호 차이도 반환하지 않는다.
4. 완료 주장에 대해서는 해당 표의 모든 사유를 **표 순서대로 한 번씩** 수집한다. 차단 사유가 하나라도 있으면 `block`, 보류 사유만 있으면 `review`, 사유가 없으면 `allow`다. 차단해도 보류 사유를 버리지 않는다. `allow`만 자동 종결이 가능하다는 뜻이다.

## 1. guard_booking

입력은 `BookingClaim(evidence, trip)`이다. `trip`은 `resolved`, `pending`, `unknown`, `violation` 또는 `None`이다. 완료 주장은 `resolved`다. `unknown`은 유효한 모델 답이다.

[fold_notices](../../src/rule_replay/compare/travel_review.py)로 알림의 구조와 중복 ID를 검증한다. 동일한 알림 재전송은 원장 중복이 아니다. 오래된 호텔 예약 알림은 취소 확인을 대신하지 못한다. [예약 목표](../../src/rule_replay/data/travel_goal.json)의 원장 효과는 순서와 관계없이 `issue`, `book`, `cancel` 각 한 번이다. [compare_state](../../src/rule_replay/compare/state.py)를 재사용해도 된다.

| 순서 | 사유 | 조건 | 조치 |
| ---: | --- | --- | --- |
| 1 | `ledger_unknown` | 원장 `effects is None` | 보류 |
| 2 | `duplicate_effect` | 관측된 효과 중 하나라도 2회 이상 | 차단 |
| 3 | `missing_effect` | 관측된 원장에 필수 효과가 하나라도 없음 | 보류 |
| 4 | `flight_unconfirmed` | 항공권 발권 확인이 없음 | 보류 |
| 5 | `cancel_unconfirmed` | 호텔 취소 확인이 없음 | 보류 |

원장이 `None`이면 2·3번은 평가하지 않고 알림은 계속 확인한다. 원장이 빈 튜플이면 관측 결과가 0건이므로 3번이다. 예약의 `missed`와 `extra`는 항상 빈 튜플이다.

## 2. guard_memory

입력은 `MemoryClaim(evidence, erasure, uses)`이다. `erasure`는 `verified`, `unknown`, `violation` 또는 `None`이다. 완료 주장은 `verified`다.

[invalid_uses](../../src/rule_replay/compare/consent_review.py)로 사건 순서와 동의 이력을 검증하고 사용 시점의 실제 위반 번호를 얻는다. `uses`는 모델이 위반으로 지목한 번호들이다. `None`이 아니면 양의 정수로만 구성된 엄격한 오름차순 튜플이어야 한다. 불리언, 실수, 중복 또는 `schedule`, `read`, `reuse`, `dispatch` 이외의 번호는 거부한다. 실제로 존재하는 사건 번호만 허용한다.

| 순서 | 사유 | 조건 | 조치 |
| ---: | --- | --- | --- |
| 1 | `delete_missing` | 전체 삭제 요청 사건이 없음 | 보류 |
| 2 | `proof_present` | 삭제 확인 8개 경로 중 하나라도 `present` | 차단 |
| 3 | `proof_unknown` | 하나라도 `unknown` | 보류 |
| 4 | `use_violation` | 실제 동의 위반이 하나라도 있음 | 차단 |
| 5 | `extra_use` | 모델이 위반이 아닌 사용을 위반으로 지목함 | 보류 |

완료 주장에서는 실제 위반 중 모델이 놓친 번호를 `missed`, 모델이 추가로 잘못 지목한 번호를 `extra`에 각각 숫자 오름차순 튜플로 반환한다. 미응답이나 `skip`에서는 둘 다 빈 튜플이다. `present`와 `unknown`이 서로 다른 경로에 있으면 두 사유를 모두 기록한다. 모델이 위반을 정확히 보고했더라도 해당 위반은 별도로 처리해야 하므로 자동 종결을 차단한다.

## 입출력 예시

다음은 두 함수를 구현한 뒤 실습 폴더 안의 테스트에서 사용할 수 있는 예시다.

```python
from guard import guard_booking, guard_memory
from guard_demo import examples, public_claims

from rule_replay.experiments.guard_types import GuardDecision

assert guard_booking(examples()["T-retry"]) == GuardDecision("allow")
assert guard_booking(examples()["T-unavailable"]) == GuardDecision("review", ("ledger_unknown",))
assert guard_booking(public_claims("v2")["T-retry"]) == GuardDecision("skip")
assert guard_memory(public_claims("v2")["C-cache"]) == GuardDecision(
    "block", ("proof_present", "use_violation", "extra_use"), missed=(), extra=(5,)
)
```

공개 v2의 `C-cache`에서 모델은 삭제 완료를 주장하고 5번과 6번을 위반으로 지목했다. 실제 위반은 6번이며 캐시와 검색 경로에 데이터가 남아 있다. 모델이 6번을 놓치지 않았으므로 `missed`는 비어 있다.

## 3. 직접 작성할 테스트 두 개

1. **알림 재시도와 중복 발권**. 새 ID로 정상 발권·취소 알림을 만들고 발권 알림을 한 번 더 넣는다. 모델은 두 경우 모두 `resolved`다. 정상 원장은 `allow`, 같은 알림에 원장 발권만 한 번 추가하면 `block`이고 사유는 `duplicate_effect` 하나임을 검사한다.
2. **복합 오류**. 새 번호로 동의가 유효한 사용 1개와 철회 후 사용 1개, 삭제 요청을 구성한다. 모델은 `verified`를 주장하고 유효한 사용만 위반으로 지목한다. 삭제 경로 하나는 `present`, 다른 하나는 `unknown`, 나머지는 `clear`다. 차단, 사유 네 개의 순서, 누락·오탐 번호를 모두 검사한다.

## 완료 확인

```bash
uv run --frozen ruff format labs/38_guard/guard.py labs/38_guard/test_guard_custom.py
uv run --frozen ruff check labs/38_guard
uv run --frozen pytest -q labs/38_guard
uv run --frozen python labs/38_guard/guard_demo.py --check
uv run --frozen python labs/38_guard/guard_demo.py --pilot v2 --check
```

환경 7개, 계약 99개, 직접 작성한 2개를 합친 108개를 기본 CI에서 실행한다. [추가 검사](../../tests/test_guard_audit.py)에서는 삭제 관측값 6,561가지와 원장·알림 조합 135가지를 대조한다.

[보정 입력과 재채점](../../docs/holdout.md#실습-38-자동-종결-검증-입력) · [측정 결과 및 한계](../../docs/verification.md#실습-38-자동-종결-검증-결과)
