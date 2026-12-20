# 실습 33 · 검토 의견 합의와 모순 찾기

[실습 32](../32_overlap/)에서는 분할 사이에서 닮은 실행을 골랐다. 이번에는 두 사람이 같은 상황으로 본 사례를 묶고, 추가 확인이 필요한 묶음을 찾는다. A와 B, B와 C가 각각 같은 사례인데 A와 C는 다른 사례라는 응답을 받으면 한 쌍씩만 확인해서는 모순을 놓친다.

## 통합 결과와 재현

[제출 커밋](https://github.com/sokldjs554/rule-replay/commit/f560353c5a2d2a69e73c733fdc5f7ee05a658cb4)의 두 함수를 [패키지](../../src/rule_replay/holdout/review_blocks.py)에 옮겼다. 환경 검사 3개, 계약 검사 44개와 [직접 작성한 테스트](test_review_custom.py) 2개를 모두 기본 CI에서 실행한다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/33_review
uv run --frozen python labs/33_review/review_demo.py --resolve
```

[버전 관리 → 검토 의견 대조](../../docs/review-blocks-desktop.png)에서 A와 C에 대한 의견을 바꾸면 묶음의 사유가 바뀐다. A~I는 가상 사례다. [오프라인 비교표](../../docs/holdout.md#실행-이력-비교표)와 실제 검토자의 응답은 웹 API에서 사용하지 않는다.

## 1. pair_decision(a, b)

두 검토자의 입력은 각각 정확히 `"same"`(같은 사례), `"different"`(다른 사례), `"unsure"`(판단 보류) 중 하나다. 한쪽이라도 이 세 문자열 이외의 값이면 `ValueError`를 발생시킨다. 대소문자나 공백을 바꾸지 않는다.

| A와 B의 의견 | 반환할 문자열 |
| --- | --- |
| 두 사람 모두 같은 사례 | `"same"` |
| 두 사람 모두 다른 사례 | `"different"` |
| 의견이 다르거나 한 명 이상 보류 | `"pending"` |

예를 들어 `pair_decision("unsure", "unsure")`와 `pair_decision("same", "different")`는 모두 `"pending"`이다. 보류는 정보 부족을 나타내는 유효한 의견이다.

## 2. review_blocks(rows)

입력은 [ReviewedPair](../../src/rule_replay/holdout/review_blocks.py)의 튜플이다. 각 행의 `left`, `right`는 사례 ID이고 `a`, `b`는 두 검토자의 의견이다. 두 의견 모두 해당 쌍 전체에 대한 판단이다.

1. ID는 비어 있지 않고 앞뒤 공백이 없는 문자열이다. 같은 ID끼리 비교하거나 동일한 쌍을 다시 넣으면 안 된다. 순서를 뒤집은 쌍도 중복이다. 모든 행과 의견을 검사하고 잘못된 입력이면 `ValueError`를 발생시킨다.
2. 1번 함수의 결과가 `same`인 두 ID만 같은 묶음으로 연결한다. 연결은 양방향이며 간접 연결도 포함한다. 다른 ID와 연결되지 않으면 혼자 한 묶음이다.
3. 최종 묶음별로 아래 표에서 **처음 해당하는 한 가지**를 적용한다. 의견 보류나 불일치로 서로 다른 묶음을 합치지 않는다.
4. 각 결과는 `Block(members, reason)`이다. members는 중복 없이 문자열 오름차순으로 정렬한 ID 튜플이다. 결과도 members 기준 오름차순으로 정렬한 튜플로 반환한다. 빈 입력과 출력할 묶음이 없는 경우 모두 `()`다.
5. 입력을 변경하지 않는다. 행 순서나 두 ID의 위치, 검토자 순서가 달라도 결과는 같다. 길이 3,000의 연결을 처리해야 한다.

| 우선순위 | 조건 | reason |
| --- | --- | --- |
| 1 | `different`인 쌍의 두 ID가 같은 묶음 안에 있다 | `"conflict"` |
| 2 | `pending`인 쌍의 한쪽 또는 양쪽이 이 묶음에 있다 | `"pending"` |
| 3 | 사례가 두 건 이상이다 | `"same"` |
| 4 | 그 밖의 단독 사례 | 출력에서 제외 |

예를 들어 다음 입력에서 B와 C를 연결하지 않는다. 두 묶음은 별도로 확인한다.

```python
rows = (
    ReviewedPair("B", "A", "same", "same"),
    ReviewedPair("B", "C", "different", "unsure"),
    ReviewedPair("C", "D", "different", "different"),
)
assert review_blocks(rows) == (
    Block(("A", "B"), "pending"),
    Block(("C",), "pending"),
)
```

`different`인 쌍이 서로 다른 묶음에 걸쳐 있으면 두 묶음의 사유에 영향을 주지 않는다. 출력에서 빠진 사례도 독립 표본으로 확정되지 않는다. 원본 삭제, 데이터 분할 변경 및 배포 승인은 이 함수의 범위 밖이다.

## 검증 결과

두 제출 테스트는 의견이 다른 쌍으로 연결된 두 묶음을 따로 보류하고, 한 묶음에 모순과 보류가 겹치면 모순을 먼저 표시하는지 확인한다. [추가 검사](../../tests/test_review_graphs.py)는 사례 네 건의 모든 비교 상태를 대조한다.

데모의 마지막 네 줄은 다음과 같다.

```text
conflict · A, B, C
pending · D
pending · E
same · F, G
```
