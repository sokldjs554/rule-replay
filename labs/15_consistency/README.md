# 실습 15 · 반복 실행의 일관성

반품 접수를 세 번 시도했다. 에이전트는 세 번 모두 승인이라고 답했다. 실제 접수 기록은 1건, 0건, 1건이었다. 판정이 바뀐 횟수는 0번이지만 이 사례는 전체 통과에 실패한다. 이번 과제에서는 같은 사례의 **반복 검증 통과율**과 **정책 판정 전환율**을 구분한다.

## 환경 준비

저장소 루트에서 작업한다. 작업 중인 파일은 먼저 저장한다. 새 브랜치는 처음 한 번만 만든다.

```sh
git fetch origin main
git switch --no-track -c practice/consistency-15 origin/main
uv sync --frozen
uv run --frozen pytest -q labs/15_consistency/test_consistency_setup.py
uv run --frozen python labs/15_consistency/consistency_demo.py
```

준비 검사 3개가 통과하고 공개 합성 기록과 ‘미구현’이 표시된다. DB와 API 키는 필요 없다. 실제 동작은 [배포 관제의 반복 검증](../../README.md#반복-검증)에서 확인할 수 있다.

## 직접 작성할 함수

[consistency.py](consistency.py)의 `analyze_consistency(case_ids, trials, k)` 본문을 작성한다. 입력은 같은 정책과 같은 평가 조건에서 실행할 예정이던 사례 ID 튜플, 실제 `Trial` 기록 튜플, 예정 반복 횟수다. 입력 순서는 임의다. 입력과 데이터 클래스는 변경하지 않는다.

| 입력 | 유효한 값 |
|---|---|
| `k` | 정수 3 또는 5 |
| `case_ids`와 `Trial.case_id` | 문자열 양끝에 `strip()`을 적용한다. 대소문자는 구별한다. 빈 ID, 계획 안의 중복 ID, 계획에 없는 기록은 거부한다. |
| `repeat` | 1부터 k까지의 정수. 같은 사례와 같은 회차가 두 번 오면 내용이 같아도 거부한다. |
| `decision` | `"승인"`, `"거절"`, `"검토"` 중 하나. `status="unknown"`일 때만 추가로 `None`이 가능하다. |
| `status` | 실행 검증 결과인 `"pass"`, `"fail"`, `"unknown"` 중 하나 |

잘못된 값은 모두 `ValueError`로 거부한다. 불리언과 실수는 정수로 받지 않는다. 계획이 비어 있어도 k를 확인하고, 이미 실패한 사례의 나머지 기록도 검증한다. 예정 회차 자체가 빠진 경우는 유효한 입력이다.

## 반환값

`Consistency(cases, all_pass, failed, incomplete, pass_k, comparable, flips, flip_rate)`를 반환한다. 개수는 정수, 비율은 반올림하지 않은 0~1 값으로 기록한다.

### 1. 사례별 검증

모든 예정 사례를 다음 세 그룹 중 하나에만 포함한다.

| 필드 | 분류 기준 |
|---|---|
| `failed` | 한 번이라도 fail이 있다. 다른 회차가 누락 또는 미확인이어도 실패가 우선한다. |
| `all_pass` | k회 모두 존재하고 매번 pass다. |
| `incomplete` | 위 두 조건에 들지 않는다. 기록이 전혀 없는 사례도 포함한다. |

`cases`는 예정 사례 수다. `pass_k`는 전체 예정 사례 중 k회 모두 통과한 사례의 비율이다. 사례가 없을 때에만 `None`이다. 미확인과 누락도 분모에 남긴다. 거절이 정답이고 실제로 접수가 없으면 검증을 통과할 수 있다.

### 2. 판정 전환

같은 사례에서 회차 번호가 정확히 1 차이 나고 양쪽 `decision`이 모두 알려진 쌍을 센다. 1→2와 2→3은 각각 한 쌍이다. 2회가 빠지거나 판정이 `None`이면 1→3을 연결하지 않는다. 검토도 알려진 정책 판정이다.

- `comparable`은 비교 가능한 쌍의 총수다. 저장 증거가 미확인이거나 검증에 실패해도 정책 판정이 알려져 있으면 비교한다.
- `flips`는 그중 두 정책 판정이 서로 다른 쌍의 수다.
- `flip_rate`는 전체 전환 수를 전체 비교 가능 쌍 수로 나눈 값이다. 비교 가능한 쌍이 없으면 `None`이다.

## 입출력 예시

```python
from consistency import Trial, analyze_consistency

rows = (
    Trial("R10", 3, "승인", "pass"),
    Trial("R10", 1, "승인", "pass"),
    Trial("R10", 2, "승인", "fail"),
)
print(analyze_consistency(("R10",), rows, 3))
# Consistency(cases=1, all_pass=0, failed=1, incomplete=0, pass_k=0.0,
#             comparable=2, flips=0, flip_rate=0.0)
```

[데모](consistency_demo.py)의 A는 전체 통과, B는 실패, C와 D는 불완전이다. 4건 중 1건이 전체 통과하고, 비교 가능한 5쌍 중 C의 첫 두 회차에서만 판정이 바뀐다. 따라서 `pass_k=0.25`, `flip_rate=0.2`다.

## 직접 작성할 테스트 두 개

[test_consistency_custom.py](test_consistency_custom.py)에서 필요한 이름을 import하고 두 테스트 본문을 완성한다.

1. 서로 다른 고정 판정을 가진 두 사례를 섞고 순서를 바꿔도 결과 전체가 같고 전환이 0회인지 확인한다.
2. 한 사례에서 다섯 번 모두 승인하고 정상 접수한 뒤, 한 회차의 접수만 누락된 경우와 비교한다. 전체 통과율이 내려가고 전환율은 유지돼야 한다.

## 검증과 제출

```sh
uv run --frozen ruff format labs/15_consistency/consistency.py labs/15_consistency/test_consistency_custom.py
uv run --frozen ruff check labs/15_consistency
uv run --frozen pytest -q labs/15_consistency
git add labs/15_consistency/consistency.py labs/15_consistency/test_consistency_custom.py
git commit -m "Implement repeat consistency metrics and custom tests"
git push -u origin HEAD:practice/consistency-15
```

기본 구성은 준비 3개, 공개 검사 49개, 직접 작성할 검사 2개다. 제출 전 기본 CI에는 준비 검사만 포함된다. 과제 검증 시 위 명령으로 폴더 전체를 실행한다. 코드 리뷰 후 반복 검증 API와 화면에 집계를 연결한다.
