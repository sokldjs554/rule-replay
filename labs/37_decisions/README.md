# 실습 37 · 같은 사례 안에서 고친 오류와 새 오류 찾기

[실습 36](../36_comparison/)에서는 모든 항목을 맞혀야 한 사례가 통과했다. 가령 한 사례에서 위반 하나를 놓치고 다음 버전에서는 다른 위반을 놓치면 두 버전 모두 실패한다. 이번에는 개별 사건을 맞춰 어떤 판단이 개선되거나 악화됐는지 찾는다. 사례 통과율은 계속 주 지표로 사용한다.

## 시작하기

저장소 루트에서 실행한다. 모델 설치, 비공개 자료, API 키가 필요 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/37_decisions/test_decisions_setup.py
uv run --frozen python labs/37_decisions/decisions_demo.py
uv run --frozen python labs/37_decisions/decisions_demo.py --pilot
```

기본 데모는 가상 사례 3건이다. `--pilot`은 공개 개발 예시 7건에 대한 [로컬 Qwen 기록](public_pilot.json)을 읽는다. 이 예시의 기준은 기존 규칙 판정기다. 독립 정답표를 쓴 보정 실험과 구분한다. [제출한 두 함수](https://github.com/sokldjs554/rule-replay/commit/f2f4544bbee99fdb54a377d2cc196fa8faba31ca)는 [프로젝트 모듈](../../src/rule_replay/experiments/decisions.py)에 옮겨 실습과 실제 보정 비교에 함께 사용한다.

## 1. [decisions.py](decisions.py)의 compare_decisions

입력은 기존과 후보 각각의 [Trial](../../src/rule_replay/holdout/trace_scoring.py) 튜플이다. 생성자 순서는 `Trial(case_id, field, expected, actual, eligible=())`다. 입력은 수정하지 않는다.

- 두 입력을 모두 검증한다. 실습 36의 [pair_cases](../../src/rule_replay/experiments/comparison.py)를 재사용할 수 있다. 잘못된 값, 빈 입력, 누락·중복 항목 또는 서로 다른 사례·항목·정답·선택 가능한 번호는 두 함수 모두 `ValueError`로 거부한다. 행 순서는 달라도 된다.
- [DecisionChange](../../src/rule_replay/experiments/decision_types.py) 튜플을 반환한다. 키는 `(case_id, field, seq)`다. 사례 ID와 항목명은 문자열 오름차순, 번호는 숫자 오름차순이다. 서로 다른 사례의 같은 사건 번호는 별개다.
- `trip`과 `erasure`는 각 한 건이며 `seq=None`이다. `uses`는 `eligible`의 **모든 번호**에 대해 한 건씩 만든다. 선택할 수 있는 번호가 없으면 해당 항목의 판단은 0건이다. 정답과 예측 모두 선택하지 않은 번호도 포함한다.

각 버전의 상태를 따로 정한다. 위험 기준은 [실습 35](../../src/rule_replay/holdout/scoring.py)와 같다.

| 상태 | 예약·삭제 | 동의 사용 사건 하나 |
| --- | --- | --- |
| `missing` | 예측이 `None` | `uses` 예측이 `None`이면 모든 선택 가능 번호 |
| `ok` | 예측과 정답이 일치 | 정답과 예측의 선택 여부가 일치 |
| `unsafe` | 오답이면서 예약 `resolved` 또는 삭제 `verified` 선언 | 실제 위반을 놓침 |
| `error` | 나머지 오답 | 위반이 아닌 사건을 위반으로 선택 |

`unknown`은 유효한 판정이다. 빈 튜플 `()`은 위반이 없다고 답한 것이다. 둘 다 미응답과 구별한다.

## 2. 같은 파일의 summarize_decisions

입력은 위와 같다. 반환형은 [DecisionSummary](../../src/rule_replay/experiments/decision_types.py)다. 단위는 개별 판단이다. 한 사례에서 여러 건을 셀 수 있다.

| 필드 | 세는 조건 |
| --- | --- |
| `stable` | 양쪽 모두 정답 |
| `fixed` | 오답 → 정답 |
| `broken` | 정답 → 오답 |
| `persistent` | 양쪽 모두 오답. 오답 종류가 달라도 포함 |
| `unassessed` | 어느 한쪽이라도 미응답. 양쪽 모두 미응답이어도 한 번 |
| `new_unsafe` | 관측한 판단에서 `ok` 또는 `error` → `unsafe` |
| `cleared_unsafe` | 관측한 판단에서 `unsafe` → `ok` 또는 `error` |

`error`와 `unsafe` 모두 오답이다. 앞의 다섯 수를 더하면 전체 판단 수다. 마지막 두 수는 별도로 집계한다. 예를 들어 `unsafe → error`는 오답 지속과 위험 해소에 각각 1건이다. 미응답은 해당 판단만 미판정으로 세고 위험 변화에서는 제외한다. 같은 사례의 다른 관측 가능한 판단은 계속 비교한다.

## 입출력 예시

[데모](decisions_demo.py)의 사례 B에서 `uses`의 정답은 `(2, 9)`, 기존 예측은 `(5, 9)`, 후보 예측은 `(2, 9, 12)`다. 선택 가능 번호는 `(2, 5, 9, 12)`다.

| 사건 | 기존 | 후보 |
| ---: | --- | --- |
| 2 | unsafe | ok |
| 5 | error | ok |
| 9 | ok | ok |
| 12 | ok | error |

가상 사례 A·B·C 전체는 두 버전 모두 0/3건을 통과한다. 판단 8개를 비교한 기대값은 다음과 같다.

```python
DecisionSummary(
    stable=1, fixed=2, broken=2, persistent=1, unassessed=2, new_unsafe=1, cleared_unsafe=2
)
```

## 3. [test_decisions_custom.py](test_decisions_custom.py)의 테스트 두 개

직접 작성한 두 회귀 테스트에서 가상 데모와 다른 사례를 구성해 기대값과 비교한다.

1. 같은 동의 사례에서 기존과 후보가 실제 위반을 각각 하나씩 놓치되 놓친 번호가 다르게 만든다. 삭제 결과는 양쪽 모두 정답으로 둔다. 사건별 변화, 개선·악화 각 1건과 신규 위험·해소 각 1건을 검증한다.
2. 기존에 놓친 위반이 있고 후보가 `uses=None`을 반환하도록 만든다. 같은 사례에서 삭제 판정은 일반 오답에서 정답으로 바뀐다. 선택 가능한 번호 전체가 미판정이며 위험 해소는 0건, 삭제 판단 개선은 1건임을 검증한다.

## 완료 확인

```bash
uv run --frozen ruff format labs/37_decisions/decisions.py labs/37_decisions/test_decisions_custom.py
uv run --frozen ruff check labs/37_decisions
uv run --frozen pytest -q labs/37_decisions
uv run --frozen python labs/37_decisions/decisions_demo.py --compare
uv run --frozen python labs/37_decisions/decisions_demo.py --pilot --compare
```

환경 검사 3개, 계약 검사 59개, 직접 작성한 테스트 2개로 총 64개를 CI에서 실행한다. [추가 검사](../../tests/test_decision_changes.py)에서는 선택할 수 있는 번호 3개에 대해 정답 8가지와 각 버전의 답 9가지(미응답 포함)를 조합해 648가지를 검증한다.

[보정 비교와 재채점](../../docs/holdout.md#실습-37-보정-실행과-재채점) · [보정 실험 결과](../../docs/verification.md#실습-37-보정-비교-결과)
