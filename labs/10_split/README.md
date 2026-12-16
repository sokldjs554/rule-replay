# 실습 10 · 평가 데이터 분할 누출 탐지

개발 중에 본 질문을 조금 바꿔 최종 평가에 넣으면 성능이 실제보다 높아 보일 수 있다. 같은 주문에서 만든 변형과 같은 질문을 다른 가족으로 잘못 분류한 사례를 찾아 보자. 데이터 동결 전에 호출할 함수다. 개발용 합성 입력만 사용한다.

## 직접 작성할 부분

1. [leakage.py](leakage.py)의 `find_leaks(cases)`를 작성한다. 입력과 반환 타입은 유지한다.
2. [my_checks.py](my_checks.py)의 두 테스트에 직접 만든 입력과 기대 결과를 넣는다. `from leakage import Case, find_leaks`를 추가한다.
3. [checks.py](checks.py)의 공개 검증 12개는 수정하지 않는다. 이 과제는 제출 전까지 기본 CI에서 제외한다.

## 요구사항

- id와 family는 대소문자를 구별하는 식별자다. 빈 값과 공백만 있는 값은 거부한다. id가 중복되거나 split이 dev, calibration, locked 중 하나가 아니어도 ValueError를 발생시킨다.
- text는 유니코드 NFKC 정규화 후 casefold를 적용한다. 앞뒤 공백을 없애고 연속 공백과 탭, 줄바꿈을 공백 한 칸으로 합친다. 결과가 비면 ValueError를 발생시킨다. 숫자와 문장부호를 지우지 않는다.
- 두 사례가 같은 family를 갖거나 정규화한 text가 같으면 연결한다. family와 text를 서로 비교하지 않는다. 간접적으로 이어지는 사례도 한 그룹이다.
- 두 종류 이상의 split에 걸친 그룹만 반환한다. 각 그룹 안의 모든 id를 오름차순 튜플로 만들고 튜플 목록도 오름차순으로 정렬한다. 입력은 수정하지 않는다. 누출이 없으면 빈 리스트를 반환한다.

## 입력과 기대 출력

```python
cases = [
    Case("A", "dev", "order-1", "배송비 환불"),
    Case("B", "dev", "order-1", "반품 기한"),
    Case("C", "locked", "order-2", "반품  기한"),
    Case("D", "calibration", "order-3", "교환 문의"),
]
assert find_leaks(cases) == [("A", "B", "C")]
```

A와 B가 같은 주문이고 B와 C의 문장이 같아서 세 사례 모두 검토 대상이다. D는 따로 남는다.

## 실행 및 제출

저장소 루트에서 실행한다. DB나 API 키는 필요 없다.

```sh
git switch -c practice/split-10
uv sync --frozen
uv run --frozen pytest -q labs/10_split/checks.py labs/10_split/my_checks.py
```

처음에는 미구현 오류가 정상이다. 14개를 모두 통과하면 아래 명령으로 제출한다.

```sh
uv run --frozen ruff format labs/10_split
uv run --frozen ruff check labs/10_split
git add labs/10_split/leakage.py labs/10_split/my_checks.py
git commit -m "Detect leakage across dataset splits"
git push -u origin HEAD
```

리뷰 후 데이터 판본 검증에 연결한다. 의미가 비슷한 문장을 찾는 별도 검색과 사람 검수는 이번 함수의 범위에 포함하지 않는다.
