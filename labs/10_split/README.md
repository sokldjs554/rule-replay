# 실습 10 · 평가 데이터 분할 누출 탐지

개발 중에 본 질문을 조금 바꿔 최종 평가에 넣으면 성능이 실제보다 높아 보일 수 있다. 같은 주문에서 만든 변형과 같은 질문을 다른 가족으로 잘못 분류한 사례를 찾는다. 데이터 등록 전에 호출한다. 개발용 합성 입력만 사용한다.

## 통합 결과

[제출 커밋 3ea5b36](https://github.com/sokldjs554/rule-replay/commit/3ea5b36a1f3906391ff16591d90302d3587515a0)의 탐색 알고리즘과 직접 작성한 두 테스트를 반영했다. [실제 모듈](../../src/rule_replay/registry/leakage.py)에서 정규화만 별도 함수로 분리해 API와 공유한다. [실습 파일](leakage.py)은 이 모듈을 다시 내보낸다. [공개 검사 12개](checks.py)와 [제출 테스트 2개](my_checks.py) 모두 기본 CI에서 실행한다.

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

## 실행

저장소 루트에서 실행한다.

```sh
uv sync --frozen
uv run --frozen pytest -q labs/10_split/checks.py labs/10_split/my_checks.py
uv run --frozen pytest -q tests/test_splits.py
```

두 번째 테스트 묶음에서 환경 변수 DATABASE_URL을 요구하는 검사는 초기화한 테스트 DB에서만 실행한다. [실행 예시](../../sdk/README.md#평가-입력-분할-검사)와 [웹 화면](../../docs/splits-desktop.png)을 참고한다.
