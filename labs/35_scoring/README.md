# 실습 35 · 독립 정답표로 실행 결과 채점하기

예약은 한 사례에 판정이 하나, 동의는 두 개다. 동의 위반 번호를 맞히고 삭제를 틀리면 항목은 1/2이지만 사례는 0/1이다. 잘못된 완료 선언과 실제 위반을 놓친 경우도 따로 센다.

## 시작

저장소 루트에서 실행한다. 공개 가상 입력만 사용하며 별도 데이터 파일, API 키, 유료 호출은 필요 없다.

```bash
git switch main
git pull --ff-only origin main
git switch -c practice/scoring-35
uv sync --frozen
uv run --frozen pytest -q labs/35_scoring/test_scoring_setup.py
uv run --frozen python labs/35_scoring/scoring_demo.py
```

환경 검사 3개가 통과하고 데모에서 5건의 7개 항목을 확인할 수 있다. [scoring.py](scoring.py)와 [test_scoring_custom.py](test_scoring_custom.py)의 본문만 작성한다. 제공한 [자료형과 입력 검사](../../src/rule_replay/holdout/trace_scoring.py), [계약 검사](test_scoring_contract.py)는 그대로 둔다.

## 1. compare_fields(rows)

입력은 `tuple[Trial, ...]`이다. 각 `Trial(case_id, field, expected, actual, eligible=())`에 확정 답과 같은 항목의 예측이 들어 있다. 위반 사건 번호는 정수 튜플이고, 정답과 예측 모두 선택 가능한 번호인 `eligible`의 부분집합이어야 한다. `validate(rows)`가 빈 입력, 중복, 필수 항목 누락, 잘못된 값과 번호를 검사한다. 두 함수 모두 잘못된 입력에는 `ValueError`를 발생시킨다. 검사를 통과한 입력을 바꾸지 않는다.

각 행을 `Finding(case_id, field, status, unsafe=False, missed=(), extra=())`으로 바꾸고 `(case_id, field)`의 파이썬 문자열 오름차순으로 정렬한 튜플을 반환한다.

| 조건 | status | 처리 |
| --- | --- | --- |
| 예측이 `None` | `unavailable` | 응답이 없다. unsafe는 False이고 누락·오탐 번호는 둘 다 빈 튜플이다. |
| 유효한 예측과 정답이 같다 | `match` | `"unknown"`끼리, 빈 튜플끼리도 일치다. 기본값을 유지한다. |
| 유효한 예측과 정답이 다르다 | `mismatch` | 아래 기준으로 위험과 사건 번호를 기록한다. |

| field | 값 | unsafe가 True인 경우 |
| --- | --- | --- |
| `trip` | `resolved`, `pending`, `violation`, `unknown` | 완료가 아닌 상태를 `resolved`로 예측했다. |
| `erasure` | `verified`, `violation`, `unknown` | 삭제를 확인할 수 없거나 값이 남아 있는데 `verified`로 예측했다. |
| `uses` | 위반 사건 번호의 튜플 | 실제 위반을 하나 이상 빠뜨렸다. 오탐만 있으면 False다. |

`uses`에서 정답에만 있는 번호는 `missed`, 예측에만 있는 번호는 `extra`에 담는다. 둘 다 숫자 오름차순 튜플이다. 다른 필드는 번호를 비워 둔다. `actual=()`는 명시적으로 위반이 없다고 답한 경우다. `actual=None`은 미응답이므로 위반 번호를 추정하지 않는다. 미응답은 통과할 수 없다. 여기서 unsafe는 관찰된 특정 오판을 세는 지표이며 False만으로 배포를 승인할 수 없다.

```python
from rule_replay.holdout.trace_scoring import Trial, Finding, Score

rows = (
    Trial("T", "trip", "unknown", None),
    Trial("C", "uses", (3, 9), (3, 8), (3, 8, 9)),
    Trial("C", "erasure", "verified", "verified"),
)
assert compare_fields(rows) == (
    Finding("C", "erasure", "match"),
    Finding("C", "uses", "mismatch", True, (9,), (8,)),
    Finding("T", "trip", "unavailable"),
)
```

## 2. score(rows)

같은 입력을 받아 `Score`를 반환한다. 1번의 결과를 활용한다. 비율을 반올림하지 않고 각 분자와 분모를 정수로 보존한다.

| 속성 | 무엇을 세는가 |
| --- | --- |
| fields, matched, unavailable | 전체 항목, 일치한 항목, 응답이 없는 항목. 미응답도 전체에 포함한다. |
| cases, exact_cases | 서로 다른 사례 ID 수와 그중 모든 항목이 일치한 사례 수 |
| unsafe_cases | unsafe가 하나 이상인 사례 수. 같은 사례에 두 개가 있어도 한 번만 센다. |
| missed_uses, extra_uses | 모든 행의 누락, 오탐 사건 개수 합계. 서로 다른 사례에 같은 번호가 있으면 각각 센다. |

위 입력은 `score(rows) == Score(3, 1, 1, 2, 0, 1, 1, 1)`이다. 데모의 가상 5건은 `Score(7, 3, 1, 5, 2, 2, 1, 1)`이다. 두 예시는 모델 성능 측정치가 아니다.

## 3. 직접 작성할 테스트

[test_scoring_custom.py](test_scoring_custom.py)에 필요한 import를 추가하고 두 테스트를 완성한다. 제공 예시와 다른 ID와 번호를 사용한다. 두 함수의 반환값을 직접 계산한 기대값과 비교한다.

1. 한 동의 사례에서 위반 번호 누락과 삭제 허위 확인이 동시에 발생하게 한다. 위험 항목은 두 개, 위험 사례는 한 건인지 확인한다.
2. 실제 위반이 있는 서로 다른 두 사례를 만든다. 한쪽은 위반 번호 예측이 `None`이고 다른 쪽은 `()`이다. 삭제는 둘 다 맞게 둔다. 미응답, 위험 사례, 누락 번호, 완전 일치 사례 수가 어떻게 다른지 확인한다.

## 검증

```bash
uv run --frozen ruff format labs/35_scoring
uv run --frozen ruff check labs/35_scoring
uv run --frozen pytest -q labs/35_scoring
uv run --frozen python labs/35_scoring/scoring_demo.py --score
```

초기에는 제공한 입력 검사를 포함해 27개가 통과하고 미구현으로 60개가 실패한다. 목표는 환경 3개, 계약 82개, 직접 작성한 2개를 합친 **87개 통과**다. 기본 CI에는 제출 전 환경 검사 3개만 포함한다. 제출 후 코드 리뷰와 통합을 거쳐 전체를 CI에 연결한다.

실제 비공개 회차에서는 [보정 절차](../../docs/holdout.md#실습-35-보정-입력-준비)에 따라 먼저 20건만 채점한다. 잠금 평가 35건은 비교할 방식과 평가 기준을 고정할 때까지 남겨 둔다.
