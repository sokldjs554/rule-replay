# 실습 11 · 조정 전 검토자 일치도

두 사람이 모두 거의 모든 주문에 승인을 주는 상황에서는 관측 일치율이 높아도 우연히 일치할 가능성도 높다. 한 정책 버전의 독립 검토표 두 개를 비교해 관측 일치율과 비가중 Cohen의 κ를 구한다. 두 표가 같아도 정답이라는 보장은 없다.

## 통합 결과

- [제출한 코드](https://github.com/sokldjs554/rule-replay/commit/3846de29d0ddf9c1e98781cf794d94c7c8e1bf04)의 계산 방식을 [검토 모듈](../../src/rule_replay/reviews/agreement.py)에 반영했다. [agreement.py](agreement.py)도 같은 함수를 불러온다.
- [공개 검사 12개](test_agreement_contract.py)와 [직접 작성한 검사 2개](test_agreement_custom.py)를 기본 CI에서 실행한다. 실습 10과 함께 실행할 수 있도록 두 테스트 파일의 이름을 바꿨다.
- [정책 검토함](../../README.md#정책-검토함)과 [비공개 검토표](../../docs/holdout.md)에서 정책별 일치도를 확인할 수 있다.

## 입력과 결과

old와 new에 별도로 호출할 함수다. 입력은 조정 전의 A, B 의견이며 순서가 다른 사전도 사례 ID로 대응시킨다. 같은 사례에 대한 조정자 표나 채점기 출력을 합치지 않는다.

```python
left = {"D": "검토", "A": "승인", "C": "검토", "B": "승인"}
right = {"A": "승인", "B": "승인", "D": "거절", "C": "검토"}
assert measure(left, right) == Agreement(4, 0, 0.75, 0.375, 0.6, ("D",))
```

| 필드 | 규칙 |
|---|---|
| paired | 양쪽 모두 유효한 판정을 내린 사례 수 |
| missing | 한쪽에 ID가 없거나 어느 쪽이든 None인 ID 수. 양쪽 모두 None이어도 한 건이다. |
| observed | 쌍을 이룬 사례에서 두 판정이 같은 비율 |
| expected | 각 판정에 대해 A의 비율과 B의 비율을 곱한 뒤 세 판정의 값을 합한다. 두 비율 모두 쌍을 이룬 사례만 분모와 분자에 넣는다. |
| kappa | (observed − expected) / (1 − expected). 음수도 그대로 반환한다. |
| disputes | 쌍이 있으나 판정이 다른 ID를 오름차순 튜플로 반환한다. |

- 승인, 거절, 검토는 모두 유효한 범주다. 미입력은 None이다. 공백뿐인 ID나 빈 ID, 허용되지 않은 판정은 한쪽에만 있더라도 ValueError를 발생시킨다.
- paired가 0이면 세 비율은 모두 None이다. expected가 1이면 kappa만 None이다. 결과를 반올림하지 않는다.

## 실행

저장소 루트에서 실행한다. DB와 모델이 필요 없다.

```sh
uv sync --frozen
uv run --frozen pytest -q labs/11_agreement
uv run --frozen pytest -q tests/test_agreement.py
```

두 번째 검사는 네 사례까지 가능한 판정과 미입력 조합 전부를 분수로 계산한 기준값과 비교한다. 개인 검토표 원문은 제출하지 않는다.
