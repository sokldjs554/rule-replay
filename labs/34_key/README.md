# 실습 34 · 독립 정답표의 불일치 검증과 조정

[실습 33](../33_review/)은 두 실행이 같은 상황인지 비교했다. 이번에는 **한 실행의 기대 결과**를 두 사람이 각각 판단한 뒤 어떤 항목만 조정할지 결정한다. 동의 위반 번호에 합의했다면 삭제 결과가 달라도 위반 번호는 보존한다.

[제출본](https://github.com/sokldjs554/rule-replay/commit/c53dbeda317fa2d2815bc23fe91d4e67abd5163e)의 두 함수를 [실제 패키지](../../src/rule_replay/holdout/answer_key.py)에 그대로 옮겼다. [실습 모듈](answer_key.py)은 같은 구현을 불러온다. [자료형](../../src/rule_replay/holdout/trace_key.py)과 [운영 절차](../../docs/holdout.md#독립-응답-대조와-정답표-확정)를 참고한다.

## 1. audit_labels(rows)

입력은 `Votes(case_id, field, a, b, eligible=())`의 튜플이다. a와 b는 같은 항목에 대해 두 검토자가 내린 판단이다. 한 행이 한 항목이다. 아래 조건을 하나라도 어기면 `ValueError`를 발생시킨다. 두 의견이 같거나 어느 한쪽이 보류한 경우에도 **양쪽 값 모두** 검사한다.

- 빈 입력은 허용하지 않는다. case_id는 비어 있지 않고 앞뒤 공백이 없는 문자열이다. 대소문자를 유지한다.
- 각 ID에는 예약의 `trip` 한 행만 있거나 동의의 `uses`와 `erasure`가 각각 한 행씩 있어야 한다. 중복, 누락, 다른 필드 및 두 업무 혼합은 허용하지 않는다. 하나의 업무만 있는 입력도 유효하다.
- 모든 필드에서 `None`은 사람이 판단을 보류했다는 뜻이다. `"unknown"`은 필요한 관측이 없다는 **유효한 답**이다. `"pending"`은 예약이 처리 중이라는 **유효한 답**이다. 대소문자나 공백을 보정하지 않는다.

| field | 보류 외에 허용되는 값 | eligible |
| --- | --- | --- |
| `trip` | `"resolved"`, `"pending"`, `"unknown"`, `"violation"` | `()` |
| `uses` | 위반한 사건 번호의 튜플. `()`은 위반 없음 | 선택 가능한 사건 번호의 튜플 |
| `erasure` | `"verified"`, `"unknown"`, `"violation"` | `()` |

사건 번호는 1 이상의 정수다. 불리언, 실수, 문자열은 허용하지 않는다. eligible과 uses는 각각 중복 없이 엄격한 오름차순의 튜플이어야 한다. 빈 튜플도 가능하다. uses의 모든 번호가 해당 행의 eligible에 있어야 한다. 정렬하거나 중복을 제거해 잘못된 입력을 통과시키지 않는다.

출력은 조정이 필요한 항목만 담은 `tuple[Issue, ...]`이다.

| 조건 | Issue의 reason |
| --- | --- |
| 하나 이상이 `None`인 경우. 둘 다 보류해도 포함 | `"deferred"` |
| 두 값 모두 보류가 아니고 서로 다른 경우 | `"disagree"` |
| 나머지 경우 | 결과에서 제외 |

`uses`는 번호가 몇 개 다르더라도 한 항목이다. 결과는 `(case_id, field)` 순으로 파이썬 문자열 오름차순 정렬한다. 전부 합의하면 `()`를 반환한다. 입력은 변경하지 않는다.

```python
rows = (
    Votes("T", "trip", "unknown", "unknown"),
    Votes("C", "uses", (3,), (), (3, 5)),
    Votes("C", "erasure", None, "verified"),
)
assert audit_labels(rows) == (
    Issue("C", "erasure", "deferred"),
    Issue("C", "uses", "disagree"),
)
```

## 2. build_key(rows, rulings)

같은 입력과 `Ruling(case_id, field, value, reason)`의 튜플을 받아 모든 항목의 최종값을 담은 `tuple[Cell, ...]`을 만든다.

1. 1번의 입력 검사를 그대로 적용한다. 조정이 필요한 `(case_id, field)`에만 정확히 한 건씩 조정 기록이 있어야 한다. 누락, 중복, 다른 ID나 필드, 합의한 항목의 재지정은 전부 `ValueError`다. 합의값을 그대로 적은 재지정도 거부한다.
2. 조정 reason은 공백을 제외하고 한 글자 이상 있는 문자열이다. value는 해당 필드와 eligible에 맞는 값이어야 하며 `None`은 허용하지 않는다. 조정자가 근거를 확인해 두 검토자와 다른 값을 선택할 수 있다.
3. 기존 합의는 `Cell(case_id, field, value, "agreement")`, 조정 결과는 `Cell(case_id, field, value, "ruling")`으로 기록한다. 조정이 필요 없으면 rulings는 빈 튜플이다.
4. 1번과 같은 순서로 정렬한다. 입력 순서에 의존하거나 입력을 수정하지 않는다. 오류가 있으면 부분 정답표를 반환하지 않는다.

```python
rulings = (
    Ruling("C", "uses", (5,), "5번의 동의 버전이 일치하지 않음"),
    Ruling("C", "erasure", "verified", "여덟 경로가 모두 비어 있음"),
)
assert build_key(rows, rulings) == (
    Cell("C", "erasure", "verified", "ruling"),
    Cell("C", "uses", (5,), "ruling"),
    Cell("T", "trip", "unknown", "agreement"),
)
```

## 3. 직접 작성한 테스트

[제출 테스트](test_key_custom.py)는 [계약 테스트](test_key_contract.py)와 별도 입력을 사용한다.

- 두 사람이 위반 사건이 없다고 합의하고 삭제 결과에서만 한 사람이 보류한 사례를 만든다. 조정 대상과 최종 정답표를 모두 검사한다. 빈 튜플과 출처까지 비교한다.
- 조정 대상이 여러 개인 상황에서 조정 건수는 맞지만 대상 하나가 빠지고 이미 합의한 항목이 대신 들어간 경우를 만든다. `pytest.raises(ValueError)`로 거부 여부를 검사한다.

## 검증

```bash
uv sync --frozen
uv run --frozen ruff format --check labs/34_key
uv run --frozen ruff check labs/34_key
uv run --frozen pytest -q labs/34_key
uv run --frozen python labs/34_key/key_demo.py --resolve
```

환경 3개, 계약 62개, 제출 테스트 2개를 모두 기본 CI에 포함한다. [공개 데모](key_demo.py)는 가상 사례 3건을 사용한다.

```text
조정 대상
Issue(case_id='C1', field='uses', reason='disagree')
Issue(case_id='T1', field='trip', reason='deferred')
정답표
Cell(case_id='C1', field='erasure', value='verified', source='agreement')
Cell(case_id='C1', field='uses', value=(4,), source='ruling')
Cell(case_id='T1', field='trip', value='pending', source='ruling')
Cell(case_id='T2', field='trip', value='unknown', source='agreement')
```
