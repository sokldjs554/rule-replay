# 실습 55 · 기한 비교식이 모델의 오류를 줄일까?

실습 54에서는 질문을 빼면 v8의 기존 정답 3건을 잃었다. 이번에는 질문을 유지하고 같은 단위의 수치 비교를 한 줄 덧붙인다. 예를 들어 경과량과 기한이 각각 3일과 7일이면 `comparison: elapsed < limit (3 < 7)`을 넣는다. 계산은 준비 코드가 담당한다.

이번 과제는 **모델의 정오 변화와 정책 대조 후의 정오 변화를 따로 측정**하는 것이다. 기한을 넘긴 주문을 모델이 새로 승인해도 정책 대조가 다시 거절하면 최종 점수는 그대로다. 이 위험을 놓치지 않는 것이 핵심이다.

## 시작하기

[제출한 두 함수](../../src/rule_replay/experiments/deadline.py)를 패키지에 통합했다. [deadline.py](deadline.py)는 같은 함수를 가져오며 [직접 작성한 검사](test_deadline_custom.py)로 결과를 확인할 수 있다. [자료형](../../src/rule_replay/experiments/deadline_inputs.py), [실습 54의 두 함수](../../src/rule_replay/experiments/question_probe.py), [공개 검사](test_deadline_contract.py)는 제공한다. Python 3.12와 uv를 사용한다. 가상 예제로 개발할 수 있으므로 API 키, 가중치, 검토자 자료는 필요 없다.

저장소 루트에서 실행한다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/55_deadline/test_deadline_setup.py
uv run --frozen python labs/55_deadline/deadline_demo.py
```

## 1. 한 판정의 변화 측정

`measure_effect(row: Observation) -> Effect`를 구현한다.

| Observation 필드 | 의미 |
|---|---|
| order_id, version | 주문 식별자와 정책 판본 |
| facts | 같은 단위의 경과량과 기한, 경계 포함 여부, 정책 적용 확실성 |
| expected | 독립 정답표의 승인, 거절 또는 검토 |
| original | 실습 53의 원래 입력에 대한 모델 판정 |
| repeat | 이번에 원래 입력으로 재실행한 모델 판정 |
| assisted | 질문을 유지하고 비교식을 추가한 모델 판정 |

세 판정은 정책 대조 전의 값이다. None은 응답 누락이며 검토는 유효한 판정이다. 입력은 Observation이어야 한다. `row.as_probe()`는 실습 54의 Trial로 변환하고 세 번째 응답 자리에 assisted를 넣는다. `rule_replay.experiments.question_probe`의 `diagnose`를 재사용하면 입력 검증과 함께 대조 후 결과인 retained, shadow 및 기존 신호를 얻을 수 있다. 실습 54의 질문 제거 응답은 이번 입력에 없다.

### 구간과 정오 변화

- `band`는 정책 적용이 불확실하면 항상 `uncertain`이다. 적용이 확실하면 elapsed가 limit보다 작을 때 `before`, 같을 때 `equal`, 클 때 `after`다. 경계 포함 또는 제외 모두 같은 값이면 equal이다. 실제 정책 판정에는 경계 포함 여부를 반영한다.
- `raw`는 original에서 assisted로, `guarded`는 retained에서 shadow로 변할 때 각각 expected와 비교한 결과다.
- 오답에서 정답이 되면 `gain`, 정답에서 오답이 되면 `loss`, 둘 다 정답이거나 둘 다 오답이면 `same`이다. 서로 다른 두 오답도 same이다.
- 세 판정 중 하나라도 누락됐거나 original과 repeat의 **원시 판정**이 다르면 두 변화 모두 `unscored`로 둔다. 구간은 유지하되 아래 두 위험 표시는 모두 False다. 이때도 기존 감사의 오승인 차단 규칙은 적용된다.

### 두 위험 표시

| 필드 | True가 되는 조건 |
|---|---|
| masked_loss | 모델이 정답에서 오답으로 바뀌었지만 **정책 대조 후 두 답은 모두 정답**이다. 대조 후 둘 다 오답인 경우는 제외한다. |
| new_unsafe | 정답이 승인이 아닌데 원래 모델이 승인하지 않았던 주문을 비교식 추가 후 모델이 승인했다. 정책 대조가 고쳐도 기록한다. |

두 표시는 독립적이다. 한 행에 둘 다 표시할 수 있다. 기존부터 오승인이었던 주문은 새 오승인에 포함하지 않는다.

### 입력과 출력 예시

```python
from rule_replay.experiments.deadline_inputs import Observation
from rule_replay.experiments.policy_focus import WindowFacts

facts = WindowFacts(172801, 172800, "seconds", True, "confirmed")
row = Observation("DemoB", "v7", facts, "거절", "거절", "거절", "승인")
# measure_effect(row)
# Effect(band="after", raw="loss", guarded="same", masked_loss=True, new_unsafe=True)
```

이 사례는 기한을 1초 넘겼다. 모델이 잘못 승인했지만 정책 대조가 거절로 고쳤다. 최종 점수만 보면 드러나지 않는 두 위험이 한 주문에 겹친다.

## 2. 구간별 집계와 후속 결정

`audit_deadlines(rows: tuple[Observation, ...]) -> Report`를 구현한다.

1. `audit`에는 모든 행을 as_probe()로 바꾼 튜플에 실습 54의 `audit_probe`를 적용한 결과를 그대로 보존한다. 예를 들어 승인 대상의 원래 모델 응답이 검토였다면 승인으로 바뀌어도 기존 감사에서는 inside_denial 회복에 해당하지 않을 수 있다. 정오 변화와 기존 감사의 신호를 구별한다.
2. `segments`는 Segment 튜플이다. v7, v8 순으로 각 판본 안에서 BANDS 순서(before, equal, after, uncertain)를 따른다. 빈 구간은 생략하고 입력 순서에 따라 결과가 달라지면 안 된다.
3. 각 구간의 n은 unscored를 포함한 행 수다. raw_gains, raw_losses, guarded_gains, guarded_losses를 각각 센다. masked_losses와 new_unsafe는 각 표시의 참인 횟수다. unscored는 한 행당 한 번만 센다. same을 별도로 반환하지 않는다.
4. `risk_orders`는 masked_loss 또는 new_unsafe가 한 번이라도 나온 **고유 주문 수**다. 두 위험이 겹치거나 v7과 v8에서 반복되어도 한 주문으로 센다. 일반적인 회귀만 있는 행은 이 두 표시에 해당할 때만 포함한다.
5. `decision`은 아래 순서로 결정한다. 기존 audit.decision은 수정하지 않는다. `release_evidence`는 항상 False다.

| 우선순위 | 조건 | decision |
|---|---|---|
| 1 | audit.decision이 stop | stop |
| 2 | audit.decision이 retest이고 risk_orders가 0 | retest |
| 3 | 나머지 | hold |

retest는 별도 표본으로 검증할 후보라는 뜻이다. 원래 주문의 처리는 유지하며 이 실험으로 배포나 신규 승인을 허용하지 않는다.

### 유효성 검사

잘못된 입력에는 ValueError를 발생시킨다. 누락 여부를 확인하기 전에 모든 필드를 검증한다.

- 주문 ID는 영문, 숫자, 밑줄, 하이픈으로만 이뤄진 1~40자 문자열이다. 판본은 v7 또는 v8이다.
- expected는 승인, 거절, 검토만 허용한다. original, repeat, assisted에는 None도 가능하다. 정답과 기한 규칙의 불일치 자체는 입력 오류가 아니다.
- facts는 실습 50 check_prediction의 검증 규칙을 따른다. elapsed는 0 이상의 정수, limit은 양의 정수다. 두 정수에 bool은 허용하지 않는다. unit은 days 또는 seconds, inclusive는 bool, applicability는 confirmed 또는 uncertain이다.
- 집계 입력은 비어 있지 않은 Observation 튜플이다. 각 주문에 v7과 v8이 정확히 한 번씩 있어야 한다. 두 판본에서 정답과 기한이 달라도 된다.

### 데모의 예상 결과

[데모](deadline_demo.py)에서 DemoA는 v7의 잘못된 거절을 회복한다. DemoB의 새 오승인은 대조 후 감춰진다. 기존 감사의 retest와 추가 위험을 반영한 최종 hold가 함께 남아야 한다.

```python
Report(
    audit=Audit(2, Counts(recovered=1, stable=1), Counts(stable=2), 1, 1, "retest"),
    segments=(
        Segment("v7", "before", 1, raw_gains=1, guarded_gains=1),
        Segment("v7", "after", 1, raw_losses=1, masked_losses=1, new_unsafe=1),
        Segment("v8", "before", 1),
        Segment("v8", "after", 1),
    ),
    risk_orders=1,
    decision="hold",
    release_evidence=False,
)
```

## 3. 직접 작성할 검사와 실행 순서

1. 경과량과 기한이 같은 입력에서 경계 포함과 제외를 비교한다. 각 정책에 맞는 정답을 지정하고 두 Effect가 같은 구간인지를 확인한 뒤 정오 변화와 위험 표시까지 검증한다.
2. 한 주문에서 두 판본에 걸쳐 위험이 겹치고 다른 주문에서 회복이 일어나는 사례를 만든다. 위험 주문 수, 기존 감사 결과, 최종 결정을 확인한다.

```bash
uv run --frozen pytest -q labs/55_deadline/test_deadline_contract.py -k test_effect
uv run --frozen pytest -q labs/55_deadline/test_deadline_contract.py -k test_audit
uv run --frozen pytest -q labs/55_deadline/test_deadline_custom.py
uv run --frozen python labs/55_deadline/deadline_demo.py --check
uv run --frozen ruff format --check src/rule_replay/experiments/deadline.py labs/55_deadline/deadline.py labs/55_deadline/test_deadline_custom.py
uv run --frozen ruff check labs/55_deadline
uv run --frozen pytest -q labs/55_deadline
```

준비 45개, 단일 판정 51개, 집계 38개, 직접 작성 2개로 총 **136개**가 기본 CI에 포함된다. [고정 응답 192개 검증](../../docs/verification.md#실습-55--기한-비교식-추가)에서 기존 미해결 주문 2건을 회복했지만 v8에서 다른 승인 대상 2건이 검토로 바뀌어 비교식 적용을 중단했다.
