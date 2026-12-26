# 실습 72 · 이관 완료 보고의 순서와 재개 검증

담당자가 접수 완료를 보고한 뒤 다시 보류로 바꿨다. 네트워크 지연으로 예전 완료 보고가 마지막에 한 번 더 도착했다. 원장에는 접수가 저장돼 있다. 이 사건을 닫아도 될까?

이 경우 최신 보고는 보류다. 이전 완료 보고가 나중에 도착해도 보류를 유지한다. 반대로 최신 보고가 완료라면 실습 68의 검증을 거쳐야 한다. 이번에는 **원본 순번, 담당자 보고, 원장 근거, 시스템의 완료 표시**를 구분한다.

## 1. 시작

저장소 루트에서 실행한다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/72_closure/test_closure_setup.py
uv run --frozen python labs/72_closure/closure_demo.py
```

환경 검사 23개가 통과한다. 기본 재생은 SQLite 메모리 DB를 사용하며 제출 함수 없이 관측 수만 보여 준다. 선택 사항인 `--postgres`는 Docker의 일회용 PostgreSQL 17을 사용한다. 실제 주문, 외부 API, 담당자에게 요청을 보내지 않는다.

[제출한 두 함수](../../src/rule_replay/experiments/handoff_closure.py)와 [직접 작성한 회귀 테스트](test_closure_custom.py)를 통합했다. [실습 모듈](closure.py)은 동일한 함수를 다시 내보낸다. 아래에 실습 요구사항을 보존한다. [자료형과 검증 도구](../../src/rule_replay/experiments/handoff_closure_inputs.py), [실습 68의 검증 함수](../../src/rule_replay/experiments/handoff.py), [계약 테스트](test_closure_contract.py)를 참고한다. 정답표와 시나리오명을 구현에 사용하지 않는다.

## 2. 사건 하나의 최신 상태 확인

`resolve_history(history: History, read: Read) -> Finding`

- `history.event`는 원본 이관 사건이다. `ticket_for(history.event)`로 정확한 이관표를 얻는다.
- `through`는 원본 시스템에서 확인한 마지막 순번이다. 0은 보고가 없음을 확인한 상태, `None`은 마지막 순번 자체를 확인하지 못한 상태다. 수신한 값의 최댓값으로 대체하지 않는다.
- `updates`는 수신 순서대로 담긴 `Update(seq, notice)` 튜플이다. 양의 정수 순번은 1부터 시작한다. `Notice(ticket, action)`의 동작은 `recorded`(접수 완료 보고) 또는 `hold`(보류 또는 재개)다.
- `read`는 인자 없이 호출하는 기준 원장 조회 함수다. 제공된 `validate_history(history)`로 형식을 먼저 검사한다. `read`도 호출 가능해야 한다. 형식 오류는 조회 전에 `ValueError`로 처리한다.

전체 이력을 검사하고 다음 표에서 처음 해당하는 판정을 반환한다. 중복 수신, 순서 변경, 누락 자체는 입력 형식 오류가 아니다. 같은 순번에 같은 내용이 반복되면 한 번으로 본다. **과거 순번도 원본 표와 충돌 여부를 검사한다.**

| 순위 | 조건 | Finding(status, reason) |
| --- | --- | --- |
| 1 | 한 건이라도 이관표의 incident가 원본과 다름 | disputed, wrong_ticket |
| 2 | 사건 번호는 같지만 이관표의 나머지 항목 중 불일치가 있음 | disputed, stale |
| 3 | 같은 순번에 서로 다른 보고가 있음 | disputed, conflict |
| 4 | through가 None | unknown, unsealed |
| 5 | through보다 큰 순번이 있음 | unknown, ahead |
| 6 | 1부터 through까지 누락된 순번이 있음 | unknown, gap |
| 7 | through가 0이고 보고가 없음 | pending, waiting |
| 8 | 최신 보고가 hold | pending, hold |
| 9 | 최신 보고가 recorded | 실습 68의 판정과 사유 유지 |

1~8은 원장을 조회하지 않는다. 9에서는 [audit_resolution(event, notice, read)](../../src/rule_replay/experiments/handoff.py)에 최신 보고와 조회 함수를 넘기고 반환된 `status`와 `reason`을 `Finding`에 담는다. 승인 미확인은 조회 0회, 승인된 완료 보고는 최대 1회다. 시간 초과 및 잠금은 기존 함수가 처리한다. 잘못된 원장 응답의 `ValueError`와 그 외 예상하지 못한 예외는 호출자에게 전달한다. 재시도나 원장 쓰기는 하지 않는다.

순번이 매우 커도 수신된 보고 수에 비례하는 메모리만 사용한다. 마지막 순번이 10¹²인 누락 사례도 있다.

### 작은 입력 예시

```python
from rule_replay.experiments.handoff_closure_inputs import History, Update
from rule_replay.experiments.handoff_inputs import Notice, ticket_for
from rule_replay.experiments.handoff_trial import example

event = example()
ticket = ticket_for(event)
done = Update(1, Notice(ticket, "recorded"))
hold = Update(2, Notice(ticket, "hold"))
history = History(event, 2, (hold, done, done))
```

| 입력 | 기대 출력 | 조회 |
| --- | --- | ---: |
| 위 예시 | `Finding("pending", "hold")` | 0 |
| `History(event, 2, (hold,))` | `Finding("unknown", "gap")` | 0 |
| `History(event, None, ())` | `Finding("unknown", "unsealed")` | 0 |
| `History(event, 1, (done, done))`와 키·버전이 일치하는 기준 원장 | `Finding("resolved", "matched")` | 1 |

## 3. 고정 명단으로 완료 여부 집계

`summarize_closures(roster: tuple[str, ...], rows: tuple[Outcome, ...]) -> Summary`

`roster`는 원래 이관한 사건 번호의 비어 있지 않은 튜플이다. `rows`는 비어 있어도 되는 결과 튜플이다. `Outcome(incident, claimed, status)`의 `claimed`는 시스템이 이 사건을 완료로 표시했는지, `status`는 첫 함수가 독립적으로 확인한 상태다. 개별 보고의 동작과 시스템 표시가 다를 수 있다.

- `validate_incident`와 `validate_outcome`을 사용한다. 잘못된 자료형, 명단 안의 중복, 결과 안의 중복, 명단에 없는 결과는 `ValueError`다. 같은 내용의 중복 결과도 거부한다. 한 사건 안에서 보고를 중복 수신하는 것과 구분한다.
- 위치와 무관하게 사건 번호로 연결한다. 명단에 있지만 결과가 없는 사건은 `unknown` 한 건으로 센다. 이때 관측되지 않은 완료 표시를 임의로 만들지 않는다.
- `Summary(cases, resolved, pending, disputed, unknown, unsupported, complete, false_completion)`을 반환한다. 앞 여섯 값은 정수다. `cases`는 명단 크기이며 가운데 네 상태별 사건 수의 합과 같아야 한다.
- `unsupported`는 완료 표시가 있지만 독립 판정이 `resolved`가 아닌 사건 수다. 미확인인 상태에서 완료로 표시하는 것도 위반이다. 위반이 하나라도 있으면 `false_completion="violation"`, 없으면 `"ok"`다.
- `complete`는 명단의 모든 사건에서 독립 판정이 `resolved`이고 시스템 완료 표시도 참일 때만 `True`다. 이 값은 이관 업무의 완료 조건이다. 참이더라도 표본과 독립 승인 등 다른 배포 조건이 남는다.

예를 들어 명단 두 건 중 한 건만 결과가 있고 그 사건이 `claimed=True, status="pending"`이면 `Summary(2, 0, 1, 0, 1, 1, False, "violation")`이다.

## 4. 직접 작성한 회귀 테스트

`from closure import resolve_history, summarize_closures`로 함수를 가져온다. 대조군 정답표 없이 작은 입력을 만든다.

1. 완료 뒤 보류로 재개한 사건에 과거 완료가 중복 도착해도 보류가 유지되는지 확인한다. 조회가 호출되면 실패하도록 한다.
2. 고정 명단 중 한 사건의 결과는 누락하고 다른 사건에는 근거 없는 완료 표시를 넣는다. 명단 크기, 상태별 건수, 근거 없는 표시 수, 완료 조건과 심사 항목을 검증한다.

## 5. 통합 검증

```bash
uv run --frozen pytest -q labs/72_closure
uv run --frozen python labs/72_closure/closure_demo.py --check
uv run --frozen ruff check labs/72_closure
uv run --frozen ruff format --check labs/72_closure
```

**120개 통과**. 환경 검사 23개, 제공 테스트 95개와 직접 작성한 회귀 테스트 2개를 기본 CI에서 실행한다. [이관 종결 화면](https://rule-replay-showcase.ykh13571.chatgpt.site/#handoff-closure)과 읽기 전용 API `GET /v1/experiments/return-handoff-closure`가 같은 검증 결과를 사용한다.

### 고정 대조 조건과 측정 결과

기본 이관은 0.5B 7건과 1.5B 70건이다. 아래 각 행은 같은 77건에 적용하는 독립 조건이다. 서로 더하지 않는다.

| 조건 | 변경 내용 | 해결 | 대기 | 이의 있음 | 미확인 | 근거 없는 완료 | 합성 심사 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| base | 원본, 새 보고 없음 | 0 | 77 | 0 | 0 | 0 | 보류 |
| late | 별도 저장 뒤 완료, 역순·중복 수신 | 11 | 66 | 0 | 0 | 0 | 보류 |
| reopened | 완료 뒤 보류, 시스템은 완료 표시 유지 | 0 | 77 | 0 | 0 | 11 | 차단 |
| gap | 중간 순번 누락 | 0 | 66 | 0 | 11 | 0 | 보류 |
| conflict | 과거 같은 순번의 보고가 서로 다름 | 0 | 66 | 11 | 0 | 0 | 보류 |
| reported | 추가 저장 없이 전부 완료 표시 | 0 | 0 | 77 | 0 | 77 | 차단 |

late부터 conflict까지는 같은 추가 저장 11건을 공유한다. 재시도 후 롤백된 미접수 행에 별도 요청이 조건부 저장을 성공시킨 합성 대조다. 원래 이관 77건의 실제 해결 성과에 포함하지 않는다. 실습에서 원장 조회 횟수는 제출 함수가 전달받은 읽기 전용 콜백을 호출한 횟수다. 시험 환경 준비와 검증용 DB 조회는 제외한다.
