# 실습 02 · 반품 정책 변경 후 어떤 사례를 먼저 확인할까?

[실습 01에서 작성한 함수](../../src/rule_replay/policy/window.py)는 반품 기한이 7일에서 14일로 바뀌면 8~14일 구간을 반환한다. 이번 과제는 그 구간과 기존 영향 지도를 이용해 **PR에서 먼저 확인할 사례**를 고르는 것이다. 배포 전 전체 검증은 그대로 유지한다.

## 시작

프로젝트 루트에서 작업한다. 브랜치를 처음 만들 때 한 번만 실행한다.

```sh
git switch main
git pull --ff-only origin main
git switch -c practice/impact-02
uv sync --frozen
uv run pytest labs/02_impact -q
```

처음에는 11개 테스트가 NotImplementedError로 실패한다. DB나 API 키는 필요 없다. 이 실습은 제출 전까지 기본 CI 테스트에서 분리되어 있다.

## 직접 작성할 코드

- [selection.py](selection.py)의 `select_cases(change, candidates)` 함수 본문을 작성한다. 데이터 클래스와 함수 서명은 유지한다.
- [test_selection.py](test_selection.py)에 기존 검사가 놓칠 수 있는 테스트 두 개를 자유롭게 설계해 추가한다. 각 테스트에서 어떤 오류를 잡으려는지 한 줄씩 적는다.
- [sample.py](sample.py)는 기본 정책과 합성 사례 12건을 읽어 함수에 넣어 준다. 선택 과정에서 정답표, 사례 ID별 정답, 모델 결과를 읽지 않는다.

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

## 검증 및 제출

```sh
uv run pytest labs/02_impact -q
uv run python labs/02_impact/sample.py
uv run ruff format labs/02_impact
uv run ruff check labs/02_impact
git add labs/02_impact/selection.py labs/02_impact/test_selection.py
git commit -m "Select policy impact cases and add regression tests"
git push -u origin practice/impact-02
```

리뷰 후 본인 함수를 운영 모듈로 옮기고 정책 비교 API와 영향 지도에 연결한다. 이 실습의 선택 결과는 정책 위반이나 실제 회귀 판정과 구분한다.
