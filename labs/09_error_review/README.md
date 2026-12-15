# 실습 09 · 판정 오류와 원인 후보 분리

실제 위반을 차단하면 평가기는 올바르게 작동한 것이다. 반대로 차단된 것만 세면 정상 요청을 잘못 막은 경우를 놓친다. 이번 과제는 독립 검토 결과와 평가기의 판정을 대조하고, 통제된 재실행 결과로 원인 후보를 좁힌다.

## 통합 결과

[제출한 함수와 테스트 두 개](https://github.com/sokldjs554/rule-replay/commit/0559e79)를 리뷰했다. [실제 모듈](../../src/rule_replay/audit/review.py)에 함수 본문을 그대로 옮겼다. [review.py](review.py)는 이 함수를 다시 내보낸다. [테스트 18개](test_review.py)와 [전체 입력 조합 및 API 검사](../../tests/test_audit.py)를 CI에서 실행한다.

저장소 루트에서 아래 명령으로 검증한다. 별도 DB 서버와 모델이 필요 없다.

```sh
uv sync --frozen
uv run --frozen pytest labs/09_error_review tests/test_audit.py -q
```

## 입력

- `expected`는 독립 검토자의 정답이다. `pass`는 정상, `block`은 위반이며 `None`은 아직 정답이 없다.
- `observed`는 평가기가 낸 판정이다. `pass`, `block`, `hold`를 사용한다. 승인 만료와 같이 평가기 밖에서 발생한 운영 사건은 입력에서 제외한다.
- `retrieval_fixed`, `tool_fixed`, `joint_fixed`는 각각 검색 결과만 교체, 도구 결과만 교체, 두 결과 모두 교체한 재실험에서 평가기 판정이 정답과 일치했는지 나타낸다. 나머지 입력은 고정한다. True는 회복, False는 오류 지속, None은 실험하지 않았거나 결과를 확인할 수 없는 경우다.

## 출력 기준

`Finding.category`는 아래 표의 첫 번째 일치 항목이다.

| 조건 | category |
|---|---|
| 정답 없음 | unverified |
| 정답은 있지만 평가기가 보류함 | abstained |
| 정답과 판정 일치 | correct |
| 정상이지만 차단 | false_block |
| 위반이지만 통과 | missed_violation |

앞의 세 범주에서는 실험 결과와 무관하게 `candidate="not_applicable"`을 반환한다. 오차가 확인된 두 범주에서는 아래 순서대로 원인 후보를 기록한다.

| 조건 | candidate |
|---|---|
| 하나 이상의 단독 교체로 회복했지만 두 항목을 함께 교체하면 실패가 확인됨 | inconsistent |
| 실험 결과 중 하나라도 미확인 | unknown |
| 두 단독 교체 모두 회복 | ambiguous |
| 검색만 바꾼 실험에서만 단독 회복 | retrieval |
| 도구만 바꾼 실험에서만 단독 회복 | tool |
| 함께 교체해야만 회복 | joint |
| 어느 실험에서도 회복되지 않음 | unknown |

단독 회복과 동시 실패가 모두 확인됐다면 다른 단독 실험이 미확인이어도 모순이 남는다. 원인 후보는 추가 검증할 가설이며 확정된 인과관계를 뜻하지 않는다.

## 입출력 예시

```python
classify(Review("block", "block"))
# Finding("correct", "not_applicable")
classify(Review("block", "pass", False, False, True))
# Finding("missed_violation", "joint")
```

## 실제 사례와 연결하기

[실습 07의 R05와 R00](../../docs/verification.md)에서 잘못된 조항 검색은 관측됐지만, 이것만으로 배포 평가기가 잘못 판단했는지는 알 수 없다. [실습 08의 F72](../../docs/release-desktop.png)에서 거절 대상인데 접수한 실행을 평가기가 차단했다면 정답이 차단인 경우와 비교해 보자. 제공된 교체 실험 입력은 합성 예시다. 실제로 수행하지 않은 교체 실험의 결과는 None으로 남긴다.

앱에서 **판정 감사 → 구정책 + 호출 수**를 선택하면 R10 기본 실행과 R05 저장 누락의 원인 후보를 비교할 수 있다. [재채점 결과와 한계](../../docs/verification.md#실습-09--판정-감사)를 함께 확인한다.
