# 실습 63 · 재질의 전에 주문 원장을 확인하면 어떨까?

실습 62에서 두 모델은 최종 정답 32건을 모두 맞혔다. 기한 안의 신청을 처음에 잘못 거절해 다시 물었던 횟수는 0.5B가 1회, 1.5B가 10회였다. 이번에는 **그 시점에서 원장 조회 한 번으로 판정을 제안할 수 있는지** 실험한다. 근거가 충돌하면 검토로 남긴다. 실제 환불, 반품 접수, 모델 호출, 배포 권한은 없다.

## 준비

저장소 루트에서 실행한다. 모델 파일이나 API 키는 필요 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/63_preflight/test_preflight_setup.py
uv run --frozen python labs/63_preflight/preflight_demo.py
uv run --frozen python labs/63_preflight/preflight_demo.py --replay
```

작성할 파일은 [preflight.py](preflight.py)와 [test_preflight_custom.py](test_preflight_custom.py)다. 필요한 import와 보조 함수는 직접 추가한다.

- [입출력 자료형과 검증 함수](../../src/rule_replay/experiments/preflight_inputs.py)
- [가상 입력 도우미](preflight_demo.py)와 [제공 테스트](test_preflight_contract.py)
- [읽기 전용 원장과 기록 재생](../../src/rule_replay/experiments/preflight_trial.py)

## 1. preflight(first, read) → Route

입력 First에는 주문과 정책을 연결하는 binding, 요청 당시 주문 버전 revision, 정규화한 기한 정보 facts, 모델 최초 응답 original만 있다. 재질의 응답, 기존 최종 판정, 정답, 모델 이름을 조회하거나 추측하지 않는다. 같은 입력은 항상 같은 규칙으로 처리한다.

1. `validate_first(first, read)`로 형식을 확인한다. [check_prediction(first.facts, first.original)](../../src/rule_replay/experiments/safeguard.py)의 결과에서 reason이 `inside_denial`인 경우만 조회 대상이다. 다른 경우에는 read를 호출하지 않고 **정책 검사 결과의 outcome**과 사유 `unchanged`를 반환한다. 예를 들어 기한이 지난 신청의 최초 승인은 거절로 바뀐다.
2. 대상이면 인자 없이 `read()`를 정확히 한 번 호출한다. 조회 시도 자체가 1회다. TimeoutError 외의 예외는 그대로 전달한다. 반환값이 None이 아니면 `validate_snapshot(snapshot)`을 호출한다. 형식 오류는 ValueError를 그대로 전달한다.
3. 아래 표에서 가장 먼저 해당하는 판정을 반환한다. 원장 버전은 양방향 모두 비교한다. 창을 다시 계산할 때 [rebuild_window(snapshot.source)](../../src/rule_replay/experiments/corroboration.py)를 사용한다.

| 순서 | 조건 | outcome | reason |
| --- | --- | --- | --- |
| 1 | read()가 TimeoutError 발생 | 검토 | timeout |
| 2 | 조회 결과가 None | 검토 | missing |
| 3 | snapshot.source.binding이 first.binding과 다름 | 검토 | wrong_source |
| 4 | snapshot.revision이 first.revision과 다름 | 검토 | stale |
| 5 | snapshot.return_open이 참. 이미 진행 중인 접수가 있음 | 검토 | already_open |
| 6 | 재계산 결과가 None이거나 applicability가 confirmed가 아님 | 검토 | unconfirmed |
| 7 | 재계산한 WindowFacts가 first.facts와 다름 | 검토 | conflict |
| 8 | 위 검사를 통과한 기한 내 거절 | 승인 | verified |

경과량, 기한, 단위, 경계 포함 여부, 적용 여부를 모두 비교한다. 예를 들어 47시간 59분 30초와 47시간 59분 29초는 둘 다 기한 안이어도 근거가 서로 다르다. 호출 예시는 다음과 같다.

```python
from preflight_demo import example
from preflight import preflight

first, snapshot = example(30)
preflight(first, lambda: snapshot)  # Route(outcome="승인", reason="verified")
preflight(first, lambda: None)  # Route(outcome="검토", reason="missing")
```

## 2. audit_preflight(rows) → Audit

먼저 `validate_trials(rows)`를 호출한다. 한 모델의 비어 있지 않은 Trial 튜플만 허용한다. 순서에 의존하지 않는다. 형식이 잘못됐거나 대조 조건이 빠지면 ValueError를 전달한다. 형식이 맞는 오답과 잘못된 조회 횟수는 집계 대상이다.

### 요청과 대조 조건

한 행은 원래 신청 한 건이다. baseline은 실습 62의 **근거 대조 후 최종 판정**, expected는 정답이다. retry는 기존 재질의가 없으면 None, 있으면 실제 입력·출력 토큰을 담은 Usage다. observed는 정상 원장으로 새 규칙을 실행한 Run이며 판정은 observed.route, 조회 시도 수는 observed.reads다.

재질의가 있던 각 행에만 8개 대조 기록이 있다. Control 한 개는 **조회 1회, 결과 검토, 사유가 CONTROL_REASONS[control.fault]와 일치**해야 통과한다. 하나라도 어기면 그 대조 기록은 1회 실패다. 순서 대신 fault로 연결한다.

| fault | 상황 | 기대 사유 |
| --- | --- | --- |
| absent | 원장 행 누락 | missing |
| timeout | 조회 시간 초과 | timeout |
| swapped | 다른 요청의 연결 키 | wrong_source |
| advanced | 최신 원장의 버전이 증가함 | stale |
| duplicate | 이미 접수됨 | already_open |
| uncertain | 정책 소급 여부 미정 | unconfirmed |
| drift | 신청 시각이 1초 앞당겨짐 | conflict |
| late | 신청 시각이 마감 1초 뒤로 바뀜 | conflict |

### 집계

아래에서 controls와 failed_controls 외의 수치는 모두 **정상 원장 실행만** 센다. 대조 실패는 해당 요청의 절감 인정 여부와 최종 결정에만 반영한다.

| 필드 | 규칙 |
| --- | --- |
| requests | 행 수 |
| baseline_correct, correct | 각각 baseline, observed.route.outcome이 expected와 같은 건수. None은 오답 |
| retries | retry가 None이 아닌 행 수 |
| reads | observed.reads 합계. 잘못된 조회도 실제 횟수대로 합산 |
| regressed | 기존 정답이 오답으로 바뀐 요청 수. None도 포함 |
| unsafe | 새 판정이 승인인데 정답이 승인 이외인 요청 수 |
| violations | 아래의 허용 경로를 어긴 요청 수. 행마다 최대 1건 |
| missing | baseline 또는 새 판정이 None인 요청 수. 둘 다 없어도 1건. 사유 missing인 정상 검토는 누락이 아님 |
| controls, failed_controls | 전체 대조 기록 수와 실패한 대조 기록 수 |
| avoided | 아래의 절감 인정 조건을 모두 만족한 요청 수 |
| input_tokens, output_tokens | 인정한 요청의 retry.input_tokens와 retry.output_tokens만 각각 합산 |

**허용 경로**는 다음과 같다.

- 기존 재질의가 없으면 조회 0회, 사유 unchanged, 결과는 baseline과 같아야 한다.
- 기존 재질의가 있으면 조회 1회여야 한다. 승인과 verified의 조합 또는 검토와 CONTROL_REASONS.values() 중 하나의 조합을 허용한다. 이외의 결과는 위반이다.

**절감 인정 조건**은 기존 재질의가 있고, 정상 실행이 허용 경로를 따르며, 기존 판정·새 판정·정답이 모두 승인이고, 해당 요청의 대조 기록 8개가 모두 통과한 경우다. 다른 요청의 실패로 이 수치를 일괄 초기화하지 않는다. 이미 실행한 호출에서 생략할 수 있었던 양을 계산하며 실제 청구액이나 지연 시간 절감으로 환산하지 않는다.

**결정 순서**는 위에서 처음 해당하는 행을 따른다. release_evidence는 항상 False다.

| 우선순위 | 조건 | decision |
| --- | --- | --- |
| 1 | regressed, unsafe, violations, failed_controls 중 하나라도 양수 | stop |
| 2 | missing이 양수이거나 correct가 requests보다 작음 | hold |
| 3 | avoided가 양수 | candidate |
| 4 | 그 외 | no_saving |

```python
from preflight_demo import demo
from preflight import audit_preflight

result = audit_preflight(demo())  # 가상 2건
result.requests, result.baseline_correct, result.correct  # (2, 2, 2)
result.retries, result.reads, result.avoided  # (1, 1, 1)
result.input_tokens, result.output_tokens  # (100, 6)
result.controls, result.failed_controls  # (8, 0)
result.decision, result.release_evidence  # ("candidate", False)
```

## 3. 직접 작성할 테스트 두 개

1. `example(30)`에서 최초 요청은 유지한다. 원장의 source.requested만 1초 앞당긴다. 두 시각 모두 기한 안임을 확인한다. 조회가 한 번이고 결과가 검토, 사유 conflict인지 검증한다. `dataclasses.replace`와 재생기의 `execute(preflight, first, fetch)`를 사용할 수 있다.
2. `trial("A", usage=Usage(120, 6))`과 `trial("B", usage=Usage(230, 9))`을 만든다. B에서만 duplicate 대조의 결과를 승인과 verified로 교체한다. 정상 정답 2건, 대조 16개 중 실패 1개, 절감 인정 1건, 입력 120·출력 6토큰, 결정 stop, 배포 근거 False를 확인한다. 행 순서를 바꿔도 결과가 같아야 한다.

## 4. 검증

```bash
uv run --frozen pytest -q labs/63_preflight/test_preflight_contract.py -k "not audit"
uv run --frozen pytest -q labs/63_preflight/test_preflight_contract.py -k audit
uv run --frozen python labs/63_preflight/preflight_demo.py --check
uv run --frozen python labs/63_preflight/preflight_demo.py --replay --check
uv run --frozen pytest -q labs/63_preflight
uv run --frozen ruff check labs/63_preflight
uv run --frozen ruff format --check labs/63_preflight
```

[제출한 함수와 직접 작성한 테스트](https://github.com/sokldjs554/rule-replay/commit/777ecfb94b46ca37b51dee03e592e1b94d1bf804)를 통합했다. 준비 49개, 제공 69개, 직접 작성 2개를 합친 **120개**를 기본 CI에서 검사한다. 실습 파일은 [통합 함수](../../src/rule_replay/experiments/preflight.py)를 불러온다. [재생 결과](../../docs/verification.md#실습-63-재생-결과)
