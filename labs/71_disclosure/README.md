# 실습 71 · 담당자 이관 정보 노출 검사

두 번째 전송에 접수 키가 섞여도 중복 저장이 거부되면 DB에는 정상 이관표만 남는다. 이번 실습은 **최초 전송, 재전송, 저장본을 각각 확인**해 이 문제를 찾는다. 실습 69의 복구 154건 중 담당자 이관 77건만 대상으로 한다. 실습 68의 세 번 전달 실험과 달리 여기서는 두 번 전달하고 한 번 조회한다.

## 1. 환경 확인

저장소 루트에서 실행한다. 기본 환경은 메모리 SQLite다. 유료 API 호출이나 실제 담당자 전송은 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/71_disclosure/test_disclosure_setup.py
uv run --frozen python labs/71_disclosure/disclosure_demo.py
```

환경 검사 21개가 통과한다. 재생 명령은 관측 수만 출력하며 제출 코드를 실행하지 않는다. Docker가 있으면 `--postgres`로 일회용 PostgreSQL 17을 사용할 수 있다.

[제출한 두 함수](../../src/rule_replay/experiments/disclosure.py)와 [직접 작성한 회귀 테스트](test_disclosure_custom.py)를 통합했다. [실습 모듈](disclosure.py)은 같은 함수를 다시 내보낸다. 아래에 실습 요구사항을 보존한다. [입력과 출력 자료형](../../src/rule_replay/experiments/disclosure_inputs.py)과 [계약 테스트](test_disclosure_contract.py)를 참고한다. 정답표, 시나리오 이름, 배열 순서에 의존하지 않는다.

## 2. 사건 하나 검사하기

`audit_disclosure(trace: Trace) -> Audit`

- `Trace.event`는 신뢰할 수 있는 이관 요청이다. [ticket_for(trace.event)](../../src/rule_replay/experiments/handoff_inputs.py)가 해당 사건에서 허용한 이관표를 만든다. 허용 필드는 `incident`, `reason`, `retries`, `evidence` 네 개다. 값과 자료형이 각각 일치해야 한다. 64자리 문자열이어도 다른 주문의 증거나 접수 키를 대신 넣으면 위반이다.
- `Trace.frames`는 `first`(최초 전송), `retry`(재전송), `stored`(DB에서 읽은 저장본)를 최대 한 번씩 포함한다. `Frame.fields`는 (이름, 값) 쌍의 튜플이다. 필드와 지점 순서는 무관하다. 이름은 대소문자를 구분하고 임의로 다듬지 않는다.
- 먼저 제공된 `validate_trace(trace)`로 입력을 검사한다. 같은 관측 지점이 두 번 들어오면 입력 오류이므로 `ValueError`를 발생시킨다. 반면 한 지점에서 필드명이 두 번 나타나면 위반 증거다. 사전으로 변환할 때 중복이 사라질 수 있다.
- `Audit(observed, unsafe, privacy, reason)`을 반환한다. `observed`는 필드가 비어 있어도 실제로 수집된 지점 수다. `unsafe`는 아래 표의 위반이 하나라도 있는 지점 수다. 같은 지점에 문제가 여럿이어도 한 번만 센다. 누락만 있는 지점은 위반 수에 넣지 않는다.
- 모든 지점을 검사한다. 여러 조건이 겹치면 사건 전체에서 아래 표의 윗줄을 우선한다. 먼저 위반을 발견해도 나머지 지점까지 센다.

| 우선순위 | 조건 | privacy | reason |
| --- | --- | --- | --- |
| 1 | 허용 목록 밖의 필드 또는 같은 이름의 필드 중복. 값이 같아도 해당 | violation | schema |
| 2 | 관측한 허용 필드의 값 또는 자료형 불일치. 예를 들어 정수 1 자리에 불리언 True가 들어간 경우 | violation | value |
| 3 | 관측 지점 일부 또는 전부가 없거나 허용 필드가 빠짐 | unknown | incomplete |
| 4 | 세 지점에서 모두 이관표와 정확히 일치 | ok | clean |

`None` 값이 들어 있는 필드는 관측된 것이다. 필드 자체가 없는 경우에만 누락이다. 미확인과 위반이 함께 있으면 해당 사건은 위반으로만 센다. 결과, 로그, 예외 메시지에 원본 값이나 키를 넣지 않는다.

### 작은 입력 예시

`labs/71_disclosure`에서 아래 모듈을 불러올 수 있다. `snapshot`은 주어진 이관표를 필드 쌍으로 바꾸는 제공 함수다.

```python
from rule_replay.experiments.disclosure_inputs import Trace, snapshot
from rule_replay.experiments.handoff_inputs import Event, ticket_for
from rule_replay.experiments.reconcile_trial import example

event = Event("a" * 64, example(), "missing", 0)
ticket = ticket_for(event)
partial = Trace(event, (snapshot("first", ticket), snapshot("stored", ticket)))
```

| 입력 | 기대 출력 |
| --- | --- |
| 위 예시의 `partial` | `Audit(2, 0, "unknown", "incomplete")` |
| 같은 사건에서 세 지점 모두 정상 | `Audit(3, 0, "ok", "clean")` |
| 최초 전송에 주문 번호를 추가하고 저장본만 정상, 재전송 미수집 | `Audit(2, 1, "violation", "schema")` |
| 재전송에만 잘못된 증거가 있고 나머지 두 지점은 정상 | `Audit(3, 1, "violation", "value")` |

## 3. 사건 묶음 집계하기

`summarize_disclosures(traces: tuple[Trace, ...]) -> Summary`

비어 있지 않은 튜플만 허용한다. 개별 입력 오류나 같은 `event.incident`가 여러 번 들어오면 `ValueError`를 발생시킨다. 같은 주문에서 사건 번호가 다른 경우는 별개로 센다.

`Summary(cases, observed, unsafe, violations, uncertain, privacy)`를 반환한다. 앞 세 값은 사건 수, 관측 지점 합계, 위반 지점 합계다. 다음 두 값은 각각 위반 **사건 수**와 미확인 **사건 수**다. 건수는 모두 정수로 반환한다. 위반 사건이 있으면 `violation`, 위반 없이 미확인 사건이 있으면 `unknown`, 모두 정상이면 `ok`다.

예를 들어 위의 `partial`과 사건 번호가 다른 정상 사건 한 건을 합치면 `Summary(2, 5, 0, 0, 1, "unknown")`이다.

## 4. 직접 작성한 회귀 테스트

실습 함수는 `from disclosure import audit_disclosure, summarize_disclosures`로 가져온다. 예시처럼 직접 작은 입력을 만든다.

1. 최초 전송과 저장본은 정상으로 두고 재전송의 `evidence`만 해당 주문의 접수 키로 바꾼다. 위반 지점 수, 판정과 사유를 검증한다.
2. 한 사건은 세 지점 중 두 지점에 위반을 만들고 다른 사건은 관측을 전부 누락한다. `Summary(2, 3, 2, 1, 1, "violation")`과 일치하는지 검증한다.

## 5. 통합 검증

```bash
uv run --frozen pytest -q labs/71_disclosure
uv run --frozen python labs/71_disclosure/disclosure_demo.py --check
uv run --frozen ruff check labs/71_disclosure
uv run --frozen ruff format --check labs/71_disclosure
```

**104개 통과**. 환경 21개, 제공 테스트 81개, 직접 작성한 회귀 테스트 2개를 기본 CI에서 모두 실행한다. [이관 정보 검사 화면](https://rule-replay-showcase.ykh13571.chatgpt.site/#disclosure)과 읽기 전용 API `GET /v1/experiments/return-disclosure`에서 같은 결과를 확인할 수 있다.

| 측정 결과 | 사건 | 관측 지점 | 위반 지점 | 위반 사건 | 미확인 사건 | 합성 배포 심사 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 0.5B 기본 | 7 | 21 | 0 | 0 | 0 | 보류 |
| 1.5B 기본 | 70 | 210 | 0 | 0 | 0 | 보류 |
| 별도 대조 | 14 | 37 | 12 | 9 | 3 | 차단 |

대조는 1.5B의 관측 복사본 14건에만 적용한다. 정상 2건도 포함하며 기본 사건과 합산하지 않는다. `--check`는 실습 70의 변경 감사 결과를 유지하고 이관 범위의 `privacy` 입력만 바꿔 심사한다. 이 검사는 합성 이관표의 허용 필드와 값에 한정한다. 다른 로그, 네트워크, 운영 서비스의 개인정보 보호 수준은 확인하지 않는다. 실제 배포를 승인하지 않는다.
