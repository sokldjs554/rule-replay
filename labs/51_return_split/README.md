# 실습 51 · 반품 평가 주문의 중복과 유사성 검사

실습 50에서 0.5B와 정책 대조를 결합한 결과는 공개 개발 주문의 v8에서 11/11이었다. 같은 주문을 문장만 바꿔 다시 평가하면 새 주문에서의 성능을 알기 어렵다. 이번에는 모델 실행 전에 **과거 주문과 겹치는 후보, 서로 겹치는 후보, 사람이 확인해야 하는 유사 질문**을 분리한다.

[입력과 자료형](../../src/rule_replay/holdout/return_pool.py) · [제출한 함수](../../src/rule_replay/holdout/return_split.py) · [공개 검사](test_return_split_contract.py) · [직접 작성한 테스트](test_return_split_custom.py)

## 시작하기

저장소 루트에서 Python 3.12와 uv로 실행한다. 비공개 자료, API 키, 모델 가중치가 필요 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/51_return_split/test_return_split_setup.py
uv run --frozen python labs/51_return_split/split_demo.py
```

첫 명령으로 환경을 맞춘 후 준비 검사 26개가 통과하면 된다. 공개 연습은 기존 65건과 별도 예시 6건을 사용한다. 실행 화면에서 시간 지문은 앞 10자리만 보여 준다. 실제 비교에는 전체 문자열을 사용한다. 두 함수는 전달받은 인자만 사용한다.

## 1. 두 주문 비교하기

`compare_orders(left: Sample, right: Sample) -> Link`

**입력 검증**은 두 인자에 모두 적용한다. 잘못된 값은 ValueError다. 임의로 자르거나 형변환하지 않는다.

| Sample 필드 순서 | 규칙 |
|---|---|
| id | 문자열 전체가 `[A-Za-z0-9_-]{1,40}`에 일치. 두 ID가 같으면 오류 |
| side | "history" 또는 "candidate". 두 인자의 side는 같아도 된다 |
| family | 같은 주문에서 파생한 사례를 묶는 ID. id와 같은 형식이며 다른 행과 같아도 된다 |
| timeline | None 또는 문자열 전체가 `[0-9a-f]{64}`인 값. 상품 종류 및 구매·수령·신청 UTC 시각의 지문 |
| question | 원문 길이 1~400자의 문자열. 아래 정규화 후 두 글자 이상이어야 한다 |

각 입력은 Sample 객체여야 한다. ID와 family는 대소문자를 구분한다. 질문에만 다음 순서로 정규화를 적용한다.

1. `unicodedata.normalize("NFKC", question)`으로 전각 등 문자 표현을 통일한다.
2. 결과에 `casefold()`를 적용한다.
3. 한 글자마다 `isalnum()`이 True인 문자만 남겨 순서대로 붙인다. 공백과 문장부호, 밑줄은 사라지고 한글과 숫자는 남는다.

정규화한 문장에서 **연속한 두 글자의 집합**을 만든다. 한 칸씩 이동하며 겹쳐 읽고 같은 쌍은 한 번만 센다. 예를 들어 ABABA에서는 ab와 ba만 남는다.

**반환값**은 `Link(left, right, reasons, common, total)`이다. 연결 여부를 정하는 임계값은 2번에서만 적용한다. 1번은 전혀 겹치지 않아도 Link를 반환한다.

| 필드 | 값 |
|---|---|
| left, right | Python 문자열 오름차순으로 정렬한 두 ID. 입력 순서를 바꿔도 같다 |
| reasons | 아래 세 근거 중 해당하는 것을 모두 정해진 순서로 담은 튜플. 없으면 빈 튜플 |
| common | 두 글자 쌍 집합의 교집합 크기. int |
| total | 각 집합 크기의 합. int. 양쪽에 있는 쌍은 각각 센다 |

근거 순서는 `family` → `timeline` → `text`다. family는 두 가족 ID가 같을 때, timeline은 **둘 다 None이 아니고** 같은 지문일 때, text는 정규화한 문장 전체가 같을 때 포함한다. 글자 쌍 집합이 같아도 원문을 정규화한 결과가 다르면 text가 아니다. 한 근거를 찾은 뒤에도 나머지 근거와 수치를 계산한다.

```python
from return_split import compare_orders, screen_pool
from rule_replay.holdout.return_pool import Sample

known = Sample("H", "history", "base", None, "가나다라마")
new = Sample("N", "candidate", "other", None, "가나다라바")
alias = Sample("P", "candidate", "base", None, "가나 다라 마!")
compare_orders(new, known)  # Link("H", "N", (), 3, 8)
compare_orders(alias, known)  # Link("H", "P", ("family", "text"), 4, 8)
```

## 2. 같은 파일에서 후보 분리하기

`screen_pool(rows: tuple[Sample, ...], threshold: int = 85) -> Screening`

- rows는 튜플이다. history와 candidate가 적어도 하나씩 있어야 한다. 모든 행이 1번의 입력 규칙을 만족하고 전체 ID가 고유해야 한다.
- threshold는 1~100의 int다. bool과 float은 허용하지 않는다. 조건 위반은 모두 ValueError다. 결과를 먼저 알았어도 다른 입력 검증을 생략하지 않는다.
- 자기 자신을 제외하고 각 쌍을 한 번씩 본다. **과거↔후보, 후보↔후보**만 비교한다. 과거↔과거는 연결하지 않는다. 1번 함수를 재사용한다.
- 직접 근거가 하나라도 있으면 유사도와 관계없이 연결한다. 근거가 없을 때는 Sørensen–Dice 유사도 `200 × common / total`이 threshold 이상이면 연결한다. 등호를 포함하고, 반올림하지 않는다. 정수끼리 비교할 수 있다.
- 채택한 모든 연결을 무방향 그래프로 본다. A와 B, B와 C를 연결했다면 A·B·C는 한 그룹이다. A와 C의 직접 연결을 임의로 추가하지 않는다. 순환 연결도 빠짐없이 보관한다.

**반환값**은 `Screening(blocked, review, clear, groups, links, status)`다.

| 필드 | 기준 |
|---|---|
| blocked | reasons가 비어 있지 않은 연결에 직접 참여한 후보. 후보끼리 직접 중복이면 둘 다 포함 |
| review | 연결이 하나 이상 있지만 blocked에 속하지 않는 후보. 같은 그룹의 다른 후보가 차단돼도 차단 상태를 전파하지 않는다 |
| clear | 어느 연결에도 참여하지 않은 후보 |
| groups | 연결된 ID들의 그룹. 과거 ID도 포함한다. 고립된 ID는 제외한다 |
| links | 채택한 Link 전부. (left, right)를 기준으로 오름차순 정렬 |
| status | blocked가 있으면 "blocked", 그 외에 review가 있으면 "review", 둘 다 비었으면 "eligible" |

세 후보 목록은 겹치지 않고 모든 후보를 포함해야 한다. 각각 ID를 한 번만 담는다. 모든 목록은 튜플이며 Python 문자열 오름차순을 사용한다. 그룹 내부를 먼저 정렬하고 그룹 튜플끼리 다시 정렬한다. 입력 순서에 의존하지 않는다.

```python
screen_pool((new, known), 75)
# Screening((), ("N",), (), (("H", "N"),), (Link("H", "N", (), 3, 8),), "review")
screen_pool((known, new))
# Screening((), (), ("N",), (), (), "eligible")
screen_pool((alias, known))
# Screening(("P",), (), (), (("H", "P"),), (Link("H", "P", ("family", "text"), 4, 8),), "blocked")
```

eligible은 이 검사를 통과했다는 뜻이다. 표현이 전혀 다른 같은 요청을 놓칠 수 있다. 유사도만으로 동일 주문 여부나 통계적 독립성을 확정하지 않는다.

## 3. [test_return_split_custom.py](test_return_split_custom.py)에서 두 검사 작성하기

공개 검사에 없는 ID와 문장을 만든다. 예상 Link와 Screening 객체 전체를 비교한다.

1. `test_unicode_and_repeated_pairs`에서 전각과 대소문자가 섞인 반복 문장을 사용한다. 정규화된 문장은 다르고 두 글자 쌍 집합은 같은 사례를 만들어 text가 비는지 검사한다. 별도 사례에서 유사도가 정수 기준값과 정확히 같은 경우와 기준값을 1 올린 경우의 연결 차이를 확인한다.
2. `test_mixed_chain_and_clean_order`에서 과거 한 건과 후보 세 건을 만든다. 과거와 첫 후보는 family만 같고, 첫 후보와 둘째 후보는 유사도만 기준 이상이어야 한다. 셋째 후보는 독립된 예시로 둔다. 그룹 하나, 차단·검토·통과 각 한 건과 입력 역순의 결과를 확인한다.

## 4. 검증하기

```bash
uv run --frozen pytest -q labs/51_return_split/test_return_split_contract.py -k test_compare
uv run --frozen pytest -q labs/51_return_split/test_return_split_contract.py -k test_screen
uv run --frozen ruff format labs/51_return_split/return_split.py labs/51_return_split/test_return_split_custom.py
uv run --frozen ruff check labs/51_return_split
uv run --frozen pytest -q labs/51_return_split
uv run --frozen python labs/51_return_split/split_demo.py --check
```

준비 26개, 함수별 공개 검사 47개와 45개, 직접 작성한 검사 2개로 **120 passed**다. 제출한 구현을 패키지에 옮겨 실습과 제품에서 공유한다. 기본 CI에 120개 전부와 [통합 검사 8개](../../tests/test_return_screening.py)를 포함한다.

## 비공개 평가와의 연결

공개 예시는 직접 중복 3건, 유사 질문 2건, 통과 1건을 의도적으로 포함한다. [별도 비공개 회차](../../docs/verification.md#실습-51--반품-평가-후보-분리)에서는 48건 모두 이 검사를 통과했다. 이 결과만으로 통계적 독립성을 보장하지 않는다. 독립 정답표 확정 전에는 모델을 실행하지 않는다.
