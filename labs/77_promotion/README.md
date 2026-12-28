# 실습 77 · 승인한 대상으로만 5% 카나리 전환하기

실습 76에서 시각 23에는 종결 11건 모두 유효했다. 하지만 다른 66건은 대기 중이다. 이 상태에서 전환을 요청해도 될까? 별도의 승인된 후보라도 심사 직후 승인이 취소되거나 다른 작업자가 먼저 전환할 수 있다.

이번 과제는 **종결 근거를 배포 심사에 반영하는 함수**와 **통과한 대상에 전환을 한 번만 요청하는 함수**를 작성하는 것이다. 실제 서비스 트래픽과 운영 DB에는 접근하지 않는다.

## 1. 시작하기

저장소 루트에서 실행한다. 기본 환경은 SQLite를 사용한다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/77_promotion/test_promotion_setup.py
uv run --frozen python labs/77_promotion/promotion_demo.py
```

[제출 구현](../../src/rule_replay/experiments/handoff_promotion.py)을 [promotion.py](promotion.py)에서 가져온다. 환경 검사 15개, [계약 테스트](test_promotion_contract.py) 72개, [직접 작성한 테스트](test_promotion_custom.py) 2개를 함께 실행한다. 구현에서 대조 이름, 실행기 정답표, 특정 명단 크기에 의존하지 않는다.

## 2. 작은 입력 예시

```python
from dataclasses import replace
from unittest.mock import Mock

from rule_replay.experiments.handoff_promotion_trial import example

review, current = example()
switch = Mock(return_value=replace(current, revision=2, percent=5))
```

이 예시에는 한 사건만 있다. 종결 유효 구간은 [4, 8], 심사 순번은 6이다. 배포 세대와 저장 개정 번호는 1이고 현재 비율은 0%다. 독립 검토자가 1초 전에 승인했다.

| 호출 | 기대 결과 |
| --- | --- |
| `assess_promotion(review)` | `Decision("pass", ())` |
| `promote_once(review, current, switch)` | `Attempt(Decision("pass", ()), "applied")` |
| 위 호출에서 switch가 None 반환 | `Attempt(Decision("pass", ()), "conflict")` |
| 위 호출에서 switch가 TimeoutError 발생 | `Attempt(Decision("pass", ()), "unknown")` |

[실습 타입과 검증 함수](../../src/rule_replay/experiments/handoff_promotion_inputs.py), [실습 76 구현](../../src/rule_replay/experiments/handoff_cutoff.py), [실습 08 배포 심사](../../src/rule_replay/release/gate.py)를 사용한다.

- `Review(evidence, request)`는 검증 입력이다. `Evidence(roster, guards, rows, cutoff)`의 roster는 전체 이관 사건 ID 튜플이다. guards는 이미 종결을 주장한 사건들이다. rows에는 조회 기록이 빠질 수 있다.
- `evidence.cutoff`는 실습 76의 논리 순번이다. `request.now`와 `approval.approved_at`은 승인 만료에 쓰는 초 단위 시각이다. 이 두 척도를 섞지 않는다.
- `request.bundle`은 명단, 종결 주장, 조회 기록, 심사 순번, 작성자와 검사 조건을 묶은 식별자다. rows의 도착 순서를 바꿔도 유지된다. generation, now, approval은 별도로 검증한다. `bind(evidence, request)`는 테스트용으로 묶음을 다시 계산하고 기존 승인은 유지한다. 이 함수는 승인을 새로 발급하지 않는다.
- `Route(bundle, generation, revision, percent)`에서 generation은 배포 세대, revision은 저장 상태의 개정 번호다. 두 수는 서로 다를 수 있다.

## 3. assess_promotion(review) → Decision

1. `validate_review`로 전체 입력을 검증한다. 요청 자체의 bundle이 원본 자료와 다르면 ValueError다. 입력을 고치거나 다시 묶어서 통과시키지 않는다. 올바른 요청에 예전 승인이 붙은 경우는 정상적인 심사 대상이다.
2. `audit_cutoff`로 이 모델의 guards, rows, cutoff를 판정한다. `Finding("resolved", "closed")`만 유효한 종결이다. 한 건이라도 다르면 이번 요청의 false_completion은 `"violation"`이다. 특히 종결을 주장한 뒤 조회 기록이 누락된 사건도 포함한다. 모두 유효하면 기존 false_completion 값을 유지한다.
3. 전체 명단에 있으나 guards에 없는 사건은 대기다. 대기만으로 허위 종결을 추가하지 않는다. 기존 complete가 True이고, 전체 명단의 모든 사건이 유효하게 종결된 경우에만 complete가 True다.
4. 원래 Request의 false_completion과 complete에만 위 결과를 반영한다. 나머지 필드와 기존 승인 기록을 보존해 `rule_replay.release.gate.evaluate`의 Decision을 그대로 반환한다. 출력 사유의 순서와 우선순위도 유지한다.

예를 들어 기존 승인을 유지한 채 bind로 예시의 심사 순번을 9로 바꾸면 `Decision("block", ("false_completion", "incomplete", "bundle"))`이다. 종결 주장은 유효하지 않고, 심사 자료가 달라져 예전 승인도 사용할 수 없다.

## 4. promote_once(review, current, switch) → Attempt

`Attempt(decision, outcome)`의 decision에는 assess_promotion 결과를 보존한다. outcome은 이번 작업자가 실제로 확인한 전환 결과다.

호출 전에 review, current, switch의 유효성을 모두 확인한다. `validate_review`, `validate_route`를 사용하고 switch는 호출 가능해야 한다. 심사가 거절될 경우라도 형식 오류는 ValueError다. 다음 표에서 위쪽 조건부터 적용한다.

| 조건 | outcome | switch 호출 |
| --- | --- | --- |
| decision.status가 pass 이외의 값 | denied | 0회 |
| current의 bundle 또는 generation이 요청과 다름 | stale | 0회 |
| 현재 비율이 이미 5%, 25%, 100% | active | 0회 |
| 모두 통과하고 0%에서 시작 | 아래 응답 표 적용 | 1회 |

전환 요청은 `Change(expected, approval, checked_at)` 하나를 위치 인자로 전달한다. expected에는 입력 current 전체, approval에는 검증한 요청의 승인 객체, checked_at에는 request.now를 넣는다. 호출자가 새 승인이나 다음 개정 번호를 만들어 보내지 않는다.

| switch 응답 | 처리 |
| --- | --- |
| 같은 bundle과 generation, revision이 정확히 1 증가하고 percent가 5인 Route | applied |
| None | conflict |
| 형식은 유효하지만 위 성공 조건과 다른 Route | mismatch |
| 형식이 잘못된 응답 | validate_route의 ValueError |
| BlockingIOError | locked |
| TimeoutError | unknown |
| 그 외 예외 | 동일한 예외 그대로 전파 |

어떤 경우에도 재시도하지 않는다. 응답 유실 직후에는 성공과 롤백을 구분할 수 없다. 검증용 실행기는 별도 연결에서 최종 상태를 읽는다. 제출 함수는 DB 객체나 실행기의 최종 상태를 사용하지 않는다.

## 5. 직접 작성할 테스트 두 개

공통 예시 또는 직접 만든 작은 입력과 Mock을 사용한다. 실행기 정답표를 가져오지 않는다.

1. `test_same_count_different_review` — 예시의 심사 순번을 6에서 7로 바꾸고 `bind`로 묶음을 갱신한다. 이전 승인 기록은 그대로 둔다. 두 순번 모두 유효하고 명단 크기도 같다. current에는 **새 요청의 bundle**을 넣는다. 기대 결과는 `Attempt(Decision("block", ("bundle",)), "denied")`이며 switch가 호출되지 않아야 한다.
2. `test_lost_reply_never_retries` — switch가 모의 저장 상태를 5%로 바꾼 뒤 TimeoutError를 발생시키도록 구성한다. 결과는 pass와 unknown이다. 저장된 값이 5%인지, 정확한 Change로 한 번만 호출했는지 확인한다.

## 6. 작성 후 검증

```bash
uv run --frozen pytest -q labs/77_promotion
uv run --frozen python labs/77_promotion/promotion_demo.py --check
uv run --frozen ruff check labs/77_promotion
uv run --frozen ruff format --check labs/77_promotion
```

기본 CI는 실습 89개를 모두 검사한다. [검증 결과](../../docs/verification.md#promotion-77)에서 별도 API 검사도 확인할 수 있다. Docker를 사용할 수 있으면 미리보기나 `--check` 뒤에 `--postgres`를 붙여 일회용 PostgreSQL 17로 확인할 수 있다.

## 7. 실험 범위와 검증 기준

[실행기](../../src/rule_replay/experiments/handoff_promotion_trial.py)는 실습 76의 일곱 조건을 모델별로 분리해 총 14개 입력으로 재현한다. 두 모델의 명단은 7건과 70건이다. 대기 66건, 정책·표본 조건, 승인 부재를 유지하므로 14개 모두 switch 호출이 없어야 한다.

별도의 control 12개는 종결 11건만 격리하고 다른 통과 조건과 승인을 합성한 시험이다. 원래 명단의 배포 가능성이나 실제 모델 성과에 합산하지 않는다.

| control 조건 | 기대한 심사와 전환 결과 | 작업자 저장 | 최종 비율 |
| --- | --- | --- | --- |
| no_approval | hold / denied | 0 | 0% |
| self, new_generation, old_bundle, outside | block / denied | 0 | 0% |
| expired | expired / denied | 0 | 0% |
| ready | pass / applied | 1 | 5% |
| revoked, deadline | pass / conflict | 0 | 0% |
| peer | pass / conflict | 0 | 5% |
| lost_commit | pass / unknown | 1 | 5% |
| lost_rollback | pass / unknown | 0 | 0% |

[실험용 저장소](../../src/rule_replay/experiments/handoff_promotion_store.py)는 임시 테이블과 세 연결을 사용한다. 단일 조건부 UPDATE에서 배포 대상, 세대, 개정 번호, 현재 비율, 승인자와 승인 시각, 만료 여부를 재검사한다. 86,400초가 되면 만료다. 두 작업자의 실행 순서와 시각 변화는 고정한다. 이 검증은 실제 라우터, 외부 주문, 운영 승인, 네트워크 장애율 측정을 포함하지 않는다.
