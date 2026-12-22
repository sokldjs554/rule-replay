# 실습 52 · 반품 정책의 독립 정답표 만들기

정책 버전이 바뀌면 한 주문의 올바른 판정도 달라질 수 있다. 두 검토자의 **같은 주문, 같은 판본**에 대한 판단을 비교하고, 합의한 판정을 유지하면서 조정이 필요한 항목만 확정한다. 두 사람이 모두 같은 답을 골라도 그 자체로 정답임이 증명되지는 않는다. 조정 전 일치도와 최종 정답표를 구분한다.

[제출한 함수](../../src/rule_replay/holdout/return_consensus.py) · [직접 작성한 검사](test_return_consensus_custom.py) · [공개 검사](test_return_consensus_contract.py) · [자료형](../../src/rule_replay/holdout/return_key.py)

## 시작하기

저장소 루트에서 실행한다. 아래 실습에는 실제 검토 파일, API 키, 모델이 필요 없다. 양식 수집과 병행할 수 있다. 비공개 응답은 Git에 올리지 않는다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/52_return_key/test_return_key_setup.py
uv run --frozen python labs/52_return_key/return_key_demo.py
```

준비 검사 25개가 통과하면 된다. 공개 예시는 가상 주문 3건이다. 실습 모듈은 실제 패키지의 구현을 가져와 같은 함수로 검증한다.

## 1. audit_votes(rows) → Audit

입력은 비어 있지 않은 `tuple[Vote, ...]`이다. 각 행은 `Vote(order_id, version, a, b)`로 두 사람의 판정을 한 쌍으로 묶는다. 다음 규칙을 위반하면 모두 ValueError를 발생시킨다. 비교 전에 모든 행을 검증한다.

- 각 행은 Vote 객체다. 주문 ID는 전체가 `[A-Za-z0-9_-]{1,40}`에 맞는 문자열이다. 대소문자를 구분한다.
- version은 문자열 `"v7"` 또는 `"v8"`이다. 주문마다 두 판본이 정확히 한 번씩 있어야 한다.
- a와 b는 각각 `"승인"`, `"거절"`, `"검토"` 또는 `None`이다. 문자열을 변환하거나 앞뒤 공백을 제거하지 않는다.
- **검토**는 정책 적용 여부가 불명확하다는 정식 판정이다. **보류**는 사람이 판단을 유보한 응답이며 입력값은 None이다. 미작성은 파일을 읽을 때 이미 거부한다.

출력은 `Audit(versions, issues, agreed_orders)`이다.

### 판본별 계산

versions는 v7, v8 순서로 `Agreement(version, total, paired, same, kappa)` 두 개를 담은 튜플이다. 세 개의 수는 각각 해당 판본의 전체 주문 수, 두 사람이 모두 판정한 주문 수, 그중 판정이 같은 주문 수다. 한 명이라도 None이면 total에만 센다. 두 사람이 모두 None이어도 일치로 세지 않는다.

유효 쌍만 사용해 가중치 없는 Cohen의 카파를 계산한다. 유효 쌍 수를 n, 일치 수를 m이라 할 때 각 범주별로 A가 선택한 횟수와 B가 선택한 횟수를 곱한 뒤 그 세 곱을 더한 값이 s다. 카파는 **(n × m − s) / (n² − s)** 이다. 분모가 0이면 None을 반환한다. 그 외에는 `fractions.Fraction`을 사용한다. 음수도 보존하고 실수로 반올림하지 않는다.

예를 들어 세 쌍이 (승인, 승인), (거절, 승인), (검토, 검토)이면 n=3, m=2, s=3이므로 카파는 Fraction(1, 2)이다. 모든 유효 판정이 한 범주로 동일하면 일치 수는 그대로 두고 카파만 None이다.

### 조정 대상과 주문 단위 합의

- 한쪽이라도 None이면 `Issue(order_id, version, "deferred")`, 두 값이 모두 유효하지만 다르면 `Issue(order_id, version, "disagree")`를 한 개 생성한다. 유효한 두 값이 같으면 쟁점이 없다.
- issues는 (order_id, version) 문자열 오름차순 튜플이다. 한 주문에서 두 개가 생길 수도 있다.
- agreed_orders는 두 판본에 모두 쟁점이 없는 **주문 수**다. v7과 v8의 판정 자체는 서로 달라도 된다. 모든 개수는 int다.

## 2. finalize_key(rows, rulings) → tuple[Answer, ...]

rows는 1번과 같은 규칙으로 검사한다. `audit_votes`를 재사용한다. rulings는 `Ruling(order_id, version, value, reason)` 객체들의 튜플이다. 조건 위반은 ValueError다.

- 모든 쟁점에 정확히 하나씩 조정이 있어야 한다. 누락, 중복, 없는 주문, 다른 판본, 이미 합의한 셀의 조정은 거부한다. 같은 답으로 덮어쓰는 것도 거부한다. 쟁점이 없으면 빈 튜플만 허용한다.
- value는 승인, 거절, 검토 중 하나다. None은 허용하지 않는다. 조정자는 별도 근거로 두 사람과 다른 판정을 선택할 수 있다. reason은 공백을 제거한 뒤에도 내용이 있는 문자열이어야 한다.
- 각 주문에 `Answer(order_id, v7, v8, adjudicated)` 하나를 반환한다. 합의한 값은 보존한다. adjudicated는 조정한 판본명만 v7, v8 순으로 담은 튜플이다. 결과는 주문 ID 문자열 오름차순이며 입력 순서에 의존하지 않는다.

### 실행 예시

`return_key_demo.py`의 ROWS와 RULINGS를 사용한다. 가상 주문이므로 실제 검토 결과와 무관하다.

| 주문 | v7 A / B | v8 A / B | 조정 |
|---|---|---|---|
| P1 | 승인 / 승인 | 승인 / 승인 | 없음 |
| P2 | 거절 / 승인 | 승인 / 승인 | v7 거절 |
| P3 | 보류 / 거절 | 검토 / 검토 | v7 거절 |

```python
audit_votes(ROWS)
# Audit((Agreement("v7", 3, 2, 1, Fraction(0)), Agreement("v8", 3, 3, 3, Fraction(1))),
#       (Issue("P2", "v7", "disagree"), Issue("P3", "v7", "deferred")), 1)
finalize_key(ROWS, RULINGS)
# (Answer("P1", "승인", "승인", ()), Answer("P2", "거절", "승인", ("v7",)),
#  Answer("P3", "거절", "검토", ("v7",)))
```

## 3. 직접 작성할 테스트 두 개

공개 예시와 다른 주문 ID와 판정을 사용한다. 예상 객체는 직접 계산해 작성한다.

1. `test_multiclass_kappa_and_deferred`에서 한 판본에 세 범주가 모두 등장하고 한쪽 보류가 있는 자료를 만든다. 다른 판본에는 두 사람 모두 보류인 행도 넣는다. 두 판본의 카파, 쟁점, 합의 주문 수를 포함해 Audit 전체를 비교한다.
2. `test_two_rulings_one_order`에서 한 주문에 보류와 불일치를 각각 만들고, 별도의 합의 주문도 추가한다. 조정을 역순으로 넣어 Answer 튜플 전체를 확인한다. 조정 하나 누락, 중복, 합의 셀 덮어쓰기 각각에 ValueError가 나는지도 검사한다.

## 4. 검증하기

```bash
uv run --frozen pytest -q labs/52_return_key/test_return_consensus_contract.py -k test_audit_examples
uv run --frozen pytest -q labs/52_return_key/test_return_consensus_contract.py -k test_finalize
uv run --frozen ruff format labs/52_return_key/return_consensus.py labs/52_return_key/test_return_consensus_custom.py
uv run --frozen ruff check labs/52_return_key
uv run --frozen pytest -q labs/52_return_key
uv run --frozen python labs/52_return_key/return_key_demo.py --check
```

총 119개는 준비 25개, 공개 계약 검사 92개, 직접 작성할 검사 2개다. 잘못된 입력 검사는 두 함수를 함께 확인한다. 기본 Python CI에서 실습 119개와 [통합 검사 19개](../../tests/test_return_resolution.py)를 실행한다. 실제 검토자 응답은 [비공개 절차](../../docs/verification.md#실습-52--반품-판정의-독립-검토)에 따라 별도로 처리한다.
