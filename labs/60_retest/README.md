# 실습 60 · 새 주문에서도 근거 대조가 효과가 있을까?

실습 59의 기준을 고정했다. 같은 수치 조건에서 문장만 바뀐 주문과 수치 조건 자체가 새로운 주문을 구분한다. 기존 재질의 판정과 근거 대조 후 판정을 같은 실행 기록에서 비교한다. 모델이나 비공개 파일 없이 공개 예제로 구현할 수 있다.

## 1. 준비

저장소 루트에서 실행한다. [실습 모듈](retest.py)은 [제출한 구현](../../src/rule_replay/experiments/retest.py)을 불러온다. [직접 작성한 두 검사](test_retest_custom.py)도 기본 CI에서 실행한다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/60_retest/test_retest_setup.py
uv run --frozen python labs/60_retest/retest_demo.py
```

[공개 예제](retest_demo.py)는 실제 평가와 분리된 가상 주문 세 건이다. [입출력과 검증 함수](../../src/rule_replay/experiments/retest_inputs.py), [실습 58의 Trial](../../src/rule_replay/experiments/residual_inputs.py), [제공 테스트](test_retest_contract.py)를 참고한다.

## 2. score_windows(rows) → Delta

먼저 제공된 `validate_slice(rows)`를 호출한다. 단일 판본의 Trial 튜플을 받는다. 순서에 의존하지 않는다. 잘못된 입력의 ValueError를 그대로 전달한다.

- 각 행에서 정답은 `prior.expected`, 변경 전은 `prior.shadow`, 변경 후는 `candidate`다. None은 오답으로 포함한다.
- `n`은 전체 행 수다. `distinct`는 서로 다른 `prior.facts` 수다. WindowFacts의 경과량·기한·단위·경계 포함·적용 여부가 모두 같아야 같은 조건이다.
- `improved`는 오답에서 정답으로, `regressed`는 정답에서 오답으로 바뀐 행 수다. 두 오답 사이의 변경은 둘 다 0이다.
- `micro`는 전체 주문의 정답률 차이(후 − 전)다. `macro`는 각 조건 안에서 같은 방식으로 구한 정답률 차이의 산술평균이다. 각 조건에 똑같은 가중치를 준다. 둘 다 소수 변환 없이 `fractions.Fraction`으로 반환한다.
- 빈 튜플은 `Delta(0, 0, 0, 0, None, None)`이다.

예제의 v8에서 2일 조건 두 건 중 한 건이 개선되고 5일 조건 한 건은 그대로다. 주문 기준 변화는 1/3, 조건 기준 변화는 (1/2 + 0) / 2 = 1/4이다.

```python
score_windows(V8)  # Delta(3, 2, 1, 0, Fraction(1, 3), Fraction(1, 4))
```

## 3. assess_retest(history, rows) → Retest

먼저 `validate_retest(history, rows)`를 호출한다. 매 주문에 v7과 v8이 하나씩 있어야 한다. 과거 자료 history는 [Profile](../../src/rule_replay/holdout/retry_pool.py) 튜플이다. Profile.v8이 None이면 해당 과거 주문에는 v7 조건만 있다.

1. 판본별로 독립적으로 집계한다. 해당 판본의 **과거** 수치 조건에 있으면 seen, 없으면 novel이다. 다른 판본의 과거 기록과 비교하지 않는다. 새 주문끼리 같은 조건이 반복돼도 history에 추가하지 않는다.
2. 판본마다 전체·seen·novel에 2절 함수를 적용해 `Breakdown(overall, seen, novel)`을 만든다. 빈 구간도 반환한다. 주 지표는 `v8.overall.micro`다.
3. [실습 58의 audit_candidate(rows)](../../src/rule_replay/experiments/residual.py)를 두 판본 전체에 적용한다. 아래 순서대로 처음 맞는 결정을 사용한다. 결과는 `Retest(v7, v8, decision)`이고 release_evidence는 항상 False다.

| 우선순위 | 조건 | decision |
| --- | --- | --- |
| 1 | 전체 감사에서 regressed, unsafe, off_scope 중 하나라도 양수 | stop |
| 2 | 전체 감사에서 missing 또는 remaining이 양수 | hold |
| 3 | v8.novel.improved가 0 (빈 구간 포함) | insufficient |
| 4 | 그 외 | observed |

`observed`는 새 조건에서 개선을 관측했다는 뜻이다. 통계적 유의성이나 배포 승인을 뜻하지 않는다.

```python
result = assess_retest(HISTORY, ROWS)
result.v7.novel  # Delta(0, 0, 0, 0, None, None)
result.v8.novel  # Delta(2, 1, 1, 0, Fraction(1, 2), Fraction(1, 2))
result.decision  # "observed"
```

## 4. 직접 작성한 테스트 두 개

두 사례는 공개 예제의 example로 구성한다.

1. v8에서 경과량이 같고 적용 여부만 다른 두 조건을 만든다. confirmed는 반복 거절 후 승인으로 회복, uncertain은 검토를 유지한다. 과거 v8에는 같은 경과량의 confirmed만 둔다. 두 조건이 분리되는지, seen과 novel의 개선 수가 각각 1과 0인지 확인한다. 검토 유지 행은 정답과 후보를 모두 검토로 둔다.
2. v8의 새 조건에서 회복되고 v7에서는 기존 정답이 오답으로 바뀌게 한다. v8의 새 조건 개선 수와 v7 회귀 수, 최종 stop, 배포 근거 False를 확인한다.

## 5. 확인

```bash
uv run --frozen pytest -q labs/60_retest/test_retest_contract.py -k score_windows
uv run --frozen pytest -q labs/60_retest/test_retest_contract.py -k assess_retest
uv run --frozen python labs/60_retest/retest_demo.py --check
uv run --frozen pytest -q labs/60_retest
uv run --frozen ruff check labs/60_retest
uv run --frozen ruff format --check labs/60_retest
```

준비 검사 27개, 제공 검사 42개, 직접 작성한 검사 2개로 총 **71개**를 기본 CI에 포함한다. 검토자 자료와 응답 파일은 저장소에 넣지 않는다.

[검증 기록](../../docs/verification.md)과 [재평가 데모](https://rule-replay-showcase.ykh13571.chatgpt.site/#retest)에서 독립 표본의 결과를 확인할 수 있다. 위 예제의 observed는 공개 연습 입력에서 나온 값이다.
