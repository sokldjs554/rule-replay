# 실습 02B · 검색 경로별 검증 후보 합치기

실습 02에서는 날짜 구간을 기준으로 먼저 볼 사례를 골랐다. 이번에는 조항 참조가 빠진 사례를 다른 검색으로 찾았을 때도 후보로 남기고, 어떤 경로 덕분에 찾았는지 보존한다.

## 실행 환경

저장소 루트에서 아래 명령을 실행한다. 브랜치는 처음에 한 번만 만든다.

```sh
git switch main
git pull --ff-only origin main
git switch -c practice/retrieval-02b
uv sync --frozen
uv run --frozen pytest labs/02b_retrieval -q
```

첫 실행에서 11개 검사가 모두 NotImplementedError로 실패하는 것이 정상이다. 제출 전까지 이 디렉터리는 기본 pytest 대상에서 제외한다. DB, 외부 모델, API 키는 필요 없다.

## 직접 작성할 부분

1. [retrieval.py](retrieval.py)의 `merge_hits(case_ids, hits)` 본문을 작성한다. 함수 서명, 자료형, 상수는 유지한다.
2. [test_retrieval.py](test_retrieval.py)에 테스트 두 개를 추가한다. 각각 어떤 실수를 잡는지 한 줄로 설명한다.
3. [audit.py](audit.py)를 실행하고 기존 판단을 유지해야 하는 사례 중 누락된 ID와 의미 검색만으로 찾은 사례가 모두 적절했는지 설명한다. 이 설명은 푸시한 뒤 채팅으로 보내면 된다.

## 입력과 출력

`case_ids`는 데이터셋 원본 순서다. `hits`의 값은 각 경로에서 발견한 ID 목록이다. 누락된 경로는 결과가 비어 있다고 본다.

| 경로 | 의미 |
|---|---|
| clause | 조항 연결 |
| keyword | 키워드 검색 |
| semantic | 의미 검색 |
| required | 반드시 확인해야 하는 경계·보호·검토 사례 |

- 어느 경로에든 등장한 ID를 원본 순서로 한 번씩만 반환한다. 검색 결과가 없는 ID는 제외한다.
- 같은 ID의 모든 근거를 `SOURCE_ORDER` 순서로 한 번씩만 기록한다. 검색 순위와 딕셔너리 삽입 순서는 결과에 영향을 주지 않는다.
- 중복된 원본 ID, 원본에 없는 검색 결과 ID, 알 수 없는 경로는 각각 ValueError를 발생시킨다. 한 경로에서 같은 결과가 여러 번 등장하는 것은 정상이다.
- 반환값은 Match의 튜플이다. 입력을 수정하지 않는다. 정답표, 모델 출력 원문, 특정 사례에 대한 지식은 함수에 사용하지 않는다.
- 원본 개수와 모든 검색 결과 길이의 합에 비례하는 시간 복잡도를 목표로 한다.

```python
case_ids = ["Z", "A", "B", "C"]
hits = {"semantic": ["B", "A", "B"], "clause": ["A"], "required": ["Z"]}
# 기대 반환값
(
    Match("Z", ("required",)),
    Match("A", ("clause", "semantic")),
    Match("B", ("semantic",)),
)
```

## 검증과 제출

```sh
uv run --frozen ruff format labs/02b_retrieval
uv run --frozen ruff check labs/02b_retrieval
uv run --frozen pytest labs/02b_retrieval -q
uv run --frozen python labs/02b_retrieval/audit.py
git add labs/02b_retrieval/retrieval.py labs/02b_retrieval/test_retrieval.py
git commit -m "Combine retrieval candidates and preserve selection reasons"
git push -u origin practice/retrieval-02b
```

`audit.py`의 목록은 누락과 오탐을 관찰할 수 있도록 만든 고정 연습 입력이다. 실제 검색 모델을 호출하지 않는다. 기본 정책 쌍의 정답표 초안은 함수 실행 후에만 읽는다. 단독 기여는 다른 경로가 찾지 못한 ID다. 누락을 없애려고 입력을 바꾸거나 정답표를 함수에 전달하지 않는다. 이 출력으로 운영 검색 성능을 추정할 수 없다.
