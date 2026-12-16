# 실습 11 · 조정 전 검토자 일치도

두 사람이 모두 거의 모든 주문에 승인을 주는 상황에서는 관측 일치율이 높아도 우연히 일치할 가능성도 높다. 한 정책 버전의 독립 검토표 두 개를 비교해 관측 일치율과 비가중 Cohen의 κ를 구한다. 두 표가 같아도 정답이라는 보장은 없다.

## 작성할 파일

- [agreement.py](agreement.py)의 measure 함수만 구현한다. 전달된 사전은 수정하지 않는다.
- [my_checks.py](my_checks.py)에 직접 만든 검증 예시 두 개를 작성한다. 필요한 import를 추가한다.
- [checks.py](checks.py)는 공개 검사 12개다. 제출 전에는 이 과제를 기본 CI에 포함하지 않는다.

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
git switch main
git pull --ff-only origin main
git switch -c practice/agreement-11
uv sync --frozen
uv run --frozen pytest -q labs/11_agreement/checks.py labs/11_agreement/my_checks.py
```

처음에는 미구현 오류가 발생한다. 14개를 통과한 뒤 두 파일만 제출한다.

```sh
uv run --frozen ruff format labs/11_agreement
uv run --frozen ruff check labs/11_agreement
git add labs/11_agreement/agreement.py labs/11_agreement/my_checks.py
git commit -m "Measure pre-adjudication reviewer agreement"
git push -u origin HEAD
```

리뷰 후 동결 전 검수 기록에 연동한다. 개인 검토표 원문은 제출하지 않는다.
