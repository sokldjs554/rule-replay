# 실습 02B · 검색 경로별 검증 후보 합치기

실습 02에서는 날짜 구간을 기준으로 먼저 볼 사례를 골랐다. 이번에는 조항 참조가 빠진 사례를 다른 검색으로 찾았을 때도 후보로 남기고, 어떤 경로 덕분에 찾았는지 보존한다.

## 실행

[제출한 함수](../../src/rule_replay/policy/retrieval.py)는 실제 검색 모듈에서 사용한다. 이 폴더의 retrieval.py는 같은 함수를 가져오며 [검사 13개](test_retrieval.py)를 기본 CI에서 실행한다.

```sh
uv sync --frozen
uv run --frozen pytest labs/02b_retrieval -q
uv run --frozen python labs/02b_retrieval/audit.py
uv run --frozen python scripts/audit_retrieval.py
```

첫 번째 감사 명령은 실습의 고정 목록을 사용한다. 두 번째 명령은 기본 정책과 질문으로 앱의 검색 경로를 실행한다. DB나 API 키는 필요 없다.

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

## 결과 해석

고정 목록에는 F49가 단 한 번도 등장하지 않는다. 의미 검색만으로 얻은 R00은 반품 사례이고 S01은 배송 확인이라 범위 밖이다. [앱의 검색 경로](../../src/rule_replay/policy/search.py)는 빠른 검증의 직접 영향·경계·보호·검토 사례를 모두 필수로 포함한다. [실행 결과와 재현 방법](../../docs/verification.md)을 참고한다.

다음 과제는 [실습 03 · 외부 상태 비교](../03_state/)다.
