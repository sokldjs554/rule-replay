# 실습 02 · 반품 정책 변경 후 어떤 사례를 먼저 확인할까?

[실습 01에서 작성한 함수](../../src/rule_replay/policy/window.py)는 반품 기한이 7일에서 14일로 바뀌면 8~14일 구간을 반환한다. 이번 과제는 그 구간과 기존 영향 지도를 이용해 **PR에서 먼저 확인할 사례**를 고르는 것이다. 배포 전 전체 검증은 그대로 유지한다.

## 실행

[제출한 함수](../../src/rule_replay/policy/selection.py)를 프로젝트 모듈로 옮겼다. 이 폴더의 selection.py는 동일한 구현을 가져온다. 기본 CI에서 실습 검사 13개를 실행한다. DB와 API 키는 필요 없다.

```sh
uv sync --frozen
uv run --frozen pytest labs/02_impact -q
uv run --frozen python labs/02_impact/sample.py
```

## 입출력 계약

`change`는 실습 01의 유효한 Change다. `expand`와 `shrink`에는 양 끝을 포함하는 정수 구간이 있다. 각 Candidate에는 고유 case_id, 기존 의존 관계 group, 구매일 기준 달력 날짜 차이 day가 있다. day는 0 이상 정수 또는 None이다. 이 실습에서 시간 단위 예외의 날짜를 직접 계산할 필요는 없다.

결과는 Selection이며 각 필드는 **입력 순서를 유지한 ID 튜플**이다. 한 사례는 최대 한 곳에만 들어간다. 빈 칸은 빈 튜플이다.

| 입력 | 보낼 곳 |
|---|---|
| 같은 ID가 두 번 이상 등장 | 범위 밖 사례까지 포함해 ValueError |
| outside | 제외 |
| guard | 날짜나 변경 방향과 무관하게 guard에 유지 |
| review | 날짜나 변경 방향과 무관하게 review에 유지 |
| linked이며 날짜가 없거나 변경 방향이 review | review |
| 날짜가 있는 linked이며 변경 방향이 same | 제외 |
| 그 외 linked 중 변화 구간 안 | direct |
| 그 외 linked 중 구간 바로 전날 또는 바로 다음 날 | boundary |
| 나머지 | 빠른 검증에서 제외 |

예를 들어 `Change("expand", 8, 14)`와 아래 입력이 주어진다.

```python
[
    Candidate("A", "linked", 10),
    Candidate("B", "linked", 15),
    Candidate("C", "guard"),
    Candidate("D", "review", 10),
    Candidate("E", "linked", 5),
]
```

기대 출력은 `Selection(review=("D",), direct=("A",), boundary=("B",), guard=("C",))`다. 입력은 변경하지 않는다. 날짜 수에 비례하는 배열을 만들지 않고 사례 수에 비례하는 시간 복잡도를 목표로 한다.

## 프로젝트 연결

기본 예제에서는 12건 중 직접 영향 3건, 인접 경계 2건, 보호 3건, 검토 1건을 고른다. 전체 조항 연결 관계는 유지한다. 이 결과를 정책 위반 또는 실제 회귀 판정으로 해석하지 않는다.

다음 과제는 [실습 02B · 검색 경로별 검증 후보 합치기](../02b_retrieval/)다.
