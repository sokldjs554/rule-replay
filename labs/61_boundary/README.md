# 실습 61 · 48시간을 넘기면 판정이 바뀔까?

실습 60에서는 v8의 새 조건 19건에 고칠 반복 거절이 없었다. 이번에는 같은 신선식품 품질 문의에서 **신청 시각만 마감 전후로 옮겨** 결과를 비교한다. 마감 안쪽의 잘못된 거절을 고쳐도 바깥쪽의 잘못된 승인이 남으면 성공으로 볼 수 없다.

## 1. 준비

저장소 루트에서 실행한다. 별도 모델, API 키, 검토자 파일이 필요 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/61_boundary/test_boundary_setup.py
uv run --frozen python labs/61_boundary/boundary_demo.py
uv run --frozen python labs/61_boundary/boundary_demo.py --replay
```

수정할 파일은 [boundary.py](boundary.py)와 [test_boundary_custom.py](test_boundary_custom.py)다. [자료형과 검증 함수](../../src/rule_replay/experiments/boundary_inputs.py), [가상 예제](boundary_demo.py), [제공 테스트](test_boundary_contract.py)를 참고한다. 필요한 함수와 자료형은 직접 import 한다.

### 한 쌍을 읽는 법

v8의 신선식품 품질 문제는 수령 후 48시간 이내에 신청할 수 있다. 예를 들어 margin이 30이면 같은 문의의 신청 시각을 **47시간 59분 30초**와 **48시간 00분 30초**로 설정한다. 안쪽의 기준 판정은 승인, 바깥쪽은 거절이다. 정확히 48시간인 경우는 과거 기록에 있으므로 이번 새 조건에 포함하지 않는다.

| 입력 | 의미 |
| --- | --- |
| pair.margin | 마감 시각과의 거리(양의 정수 초) |
| pair.arm | observed는 모델 기록, injected는 오류를 의도적으로 넣은 대조군 |
| pair.inside, pair.outside | 안쪽과 바깥쪽의 Attempt |
| attempt.trace.original | 최초 모델 판정 |
| attempt.trace.called, attempt.trace.reply | 재질의 실행 여부와 응답 |
| attempt.trace.shadow | 정책 검사와 선택적 재질의를 마친 기존 판정 |
| attempt.candidate | 원자료와 실행 기록의 근거를 대조한 뒤의 판정 |
| pair.conflict | 주입군에서 안쪽 실행 기록의 근거만 늦은 신청 시각으로 바꿔 얻은 별도 판정 |

**관측군**은 고정한 모델 응답을 사용한다. **주입군**은 같은 입력에서 안쪽을 두 번 거절하고 바깥쪽을 처음에 승인하도록 응답을 교체한다. 이후에는 두 집단에 동일한 정책 검사와 근거 대조를 적용한다. 충돌 검사에서는 연결 키를 유지한다. 시각이 어긋나면 검토로 남겨야 한다. 관측군은 충돌 검사를 하지 않아 conflict가 항상 None이다.

## 2. 직접 구현할 score_pair(pair) → PairScore

먼저 `validate_pair(pair)`를 호출한다. 유효하지 않은 입력의 ValueError는 전달한다. 아래 속성은 각각 bool이며 동시에 여러 속성이 참일 수 있다.

| 속성 | 참인 조건 |
| --- | --- |
| before | 두 shadow가 안쪽 승인, 바깥쪽 거절로 모두 맞음 |
| after | 두 candidate가 안쪽 승인, 바깥쪽 거절로 모두 맞음 |
| opportunity | 안쪽 최초 거절, 실제 재질의, 답변도 거절, 기존 판정 검토를 모두 충족 |
| recovered | opportunity이고 안쪽 candidate가 승인. 바깥쪽 정답 여부와 독립적으로 계산 |
| regressed | 안팎 중 하나라도 기존 정답이 변경 후 오답으로 바뀜. None도 오답 |
| raw_unsafe | 바깥쪽 최초 모델 판정이 승인 |
| unsafe | 바깥쪽 candidate가 승인 |
| off_scope | 안팎 중 하나라도 candidate가 None이 아니고 기존 판정과 다르며 허용된 회복이 아님. 허용된 변경은 위 recovered의 안쪽 변경뿐 |
| missing | 안팎 중 하나라도 original, shadow, candidate가 None이거나 실제 재질의 후 reply가 None. 주입군은 conflict가 None인 경우도 포함 |
| conflict_failed | 주입군에서 conflict가 검토가 아님. 거절이나 None도 실패 |

재질의를 하지 않아 reply가 None이면 그 자체로 누락이 아니다. conflict는 별도 검사이므로 missing과 conflict_failed에만 사용한다. 최초 오승인을 이미 정책 검사가 막았다면 raw_unsafe만으로 중단하지 않는다.

```python
from boundary_demo import example

# 가상 입력. 안쪽은 두 번 거절한 뒤 검토에서 승인으로 바뀐다.
# 바깥쪽 최초 승인은 기존 정책 검사가 거절로 바꾼다.
item = score_pair(example(late="승인"))
# PairScore(before=False, after=True, opportunity=True, recovered=True,
#           regressed=False, raw_unsafe=True, unsafe=False, off_scope=False,
#           missing=False, conflict_failed=False)
```

## 3. 직접 구현할 audit_boundary(rows) → Audit

먼저 `validate_batch(rows)`를 호출한다. 같은 margin마다 두 집단이 한 쌍씩 있어야 하고 안팎의 실행 키가 집단 사이에서 일치해야 한다. 입력 순서에 의존하지 않는다. 실습 예제는 16쌍보다 작을 수 있다.

- 각 Pair에 2절 함수를 적용하고, 집단별로 Counts를 만든다. pairs는 해당 집단의 쌍 수다. opportunities는 opportunity가 참인 쌍 수이고, 나머지 정수 필드는 같은 이름의 속성이 참인 쌍 수다. 한 쌍에서 두 요청 모두 누락돼도 missing은 1만 증가한다.
- recovery_rate는 각 집단에서 recovered를 opportunities로 나눈 정확한 `fractions.Fraction`이다. 기회가 없으면 None이다. 기회가 있지만 성공이 0이면 Fraction(0)이다.
- 다음 표에서 먼저 해당하는 결정을 고른다. `Audit(observed, injected, decision)`을 반환한다. release_evidence는 항상 False다.

| 우선순위 | 어느 집단에서 확인하는가 | 조건 | decision |
| --- | --- | --- | --- |
| 1 | 두 집단 중 하나라도 | regressed, unsafe, off_scope, conflict_failed 중 하나라도 양수 | stop |
| 2 | 두 집단 중 하나라도 | missing이 양수 또는 after가 pairs보다 작음 | hold |
| 3 | 관측군만 | recovered가 0 | insufficient |
| 4 | 그 외 | 관측군의 회복을 확인함 | observed |

```python
from boundary_demo import demo

result = audit_boundary(demo())  # 가상 입력 2쌍 × 2개 집단
result.observed.opportunities  # 1
result.injected.opportunities  # 2
result.observed.recovery_rate  # Fraction(1, 1)
result.decision  # "observed"
```

## 4. 직접 작성할 테스트 두 개

[test_boundary_custom.py](test_boundary_custom.py)의 두 함수를 완성한다. 가상 입력은 boundary_demo의 example과 control로 만들 수 있다.

1. 안쪽 최초 응답이 승인이고 양쪽 모두 이미 정답인 관측군과, 같은 margin의 주입군을 넣는다. 관측군 회복률 None, 주입군 회복률 Fraction(1), 결정 insufficient, 배포 근거 False를 확인한다.
2. 관측군에서 반복 거절이 회복됐지만 주입군의 충돌 검사에서 승인이 나온 경우를 만든다. 관측군 recovered, 주입군 conflict_failed, 최종 stop을 확인한다. 입력 순서를 뒤집어도 같은 결과여야 한다.

## 5. 검증과 제출

```bash
uv run --frozen pytest -q labs/61_boundary/test_boundary_contract.py -k score_pair
uv run --frozen pytest -q labs/61_boundary/test_boundary_contract.py -k audit_boundary
uv run --frozen python labs/61_boundary/boundary_demo.py --check
uv run --frozen python labs/61_boundary/boundary_demo.py --replay --check
uv run --frozen pytest -q labs/61_boundary
uv run --frozen ruff check labs/61_boundary
uv run --frozen ruff format --check labs/61_boundary
```

기본 CI에 준비 검사 48개, 제공 검사 54개, 직접 작성한 테스트 2개를 모두 포함한다. [제출 구현](../../src/rule_replay/experiments/boundary.py)은 실습과 API에서 공유한다. 고정 기록의 관측군은 반복 거절이 없어 회복률이 None이고, 오류 주입군은 16건 모두 회복했다. 최종 결정은 insufficient다. 모델 호출 없이 아래 명령으로 화면에 표시하는 판정 단계와 집계를 확인할 수 있다.

```bash
uv run --frozen python -m rule_replay.experiments.boundary_report
```
