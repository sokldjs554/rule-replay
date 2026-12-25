# 실습 64 · 원장 확인 후 중복 접수 방지

신선식품 반품을 확인한 두 상담원이 같은 버전의 주문을 보고 있다. 먼저 접수한 쪽의 응답이 끊기면 다른 연결에서 재시도할 수도 있다. **두 번째 접수를 막으면서 이미 성공한 요청을 알아보는 것**이 목표다.

## 시작하기

저장소 루트에서 실행한다. 실습 63의 고정 기록을 읽고 임시 SQLite 파일에만 쓴다. 실제 주문, 환불, 애플리케이션 DB, 모델 호출, API 키는 사용하지 않는다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/64_reservation/test_reservation_setup.py
uv run --frozen python labs/64_reservation/reservation_demo.py
uv run --frozen python labs/64_reservation/reservation_demo.py --replay
```

제출 파일은 [reservation.py](reservation.py)와 [test_reservation_custom.py](test_reservation_custom.py)다. [자료형과 입력 검증](../../src/rule_replay/experiments/reservation_inputs.py), [실행기](../../src/rule_replay/experiments/reservation_trial.py), [제공 테스트](test_reservation_contract.py)를 참고한다.

## 1. reserve(db, intent) → Status

`db`는 Python 3.12 이상의 sqlite3.Connection이다. 자동 커밋을 켰고 잠금 대기 시간은 0초다. 한 행은 주문 하나이며 한 주문에는 현재 접수가 최대 하나 있다.

| orders 열 | 의미 |
| --- | --- |
| binding TEXT PRIMARY KEY | 주문과 정책을 연결하는 식별자 |
| revision INTEGER | 주문 상태가 바뀔 때 증가하는 버전 |
| owner TEXT | 접수한 요청의 키. 미접수면 SQL NULL |

`Intent(binding, revision, key, route)`는 실습 63에서 확인한 버전, 접수 시도에 부여한 키, 판정을 담는다. 같은 신청을 재전송할 때는 키와 최초 버전을 그대로 보낸다. 다른 신청은 같은 주문을 가리켜도 다른 키를 쓴다. 키 비교는 해당 binding 안에서만 한다.

1. SQL 실행 전에 `validate_intent(intent)`를 호출한다. 형식 오류는 ValueError를 그대로 전달한다. 정상 형식이라도 `Route("승인", "verified")`와 정확히 일치하지 않으면 SQL 없이 `"review"`를 반환한다.
2. 첫 SQL은 **조건부 UPDATE 한 문장**이다. 요청한 주문이 존재하고 버전이 같으며 미접수일 때만 owner에 요청 키를 넣고 버전을 1 올린다. 비교와 변경이 한 문장 안에서 일어나야 한다. 한 행을 변경했으면 추가 SQL 없이 `"created"`를 반환한다.
3. 변경한 행이 0개일 때만 SELECT 한 번으로 해당 주문을 확인한다. 실행기의 `read(db, binding)`을 사용해도 된다. owner가 요청 키이고 현재 버전이 최초 요청 버전보다 정확히 1 크면 `"replayed"`다. 나머지는 모두 `"review"`다. 기존 행에 같은 값을 다시 쓰거나 누락된 주문을 생성하면 안 된다.
4. sqlite3.OperationalError 중 SQLite 기본 오류 코드가 SQLITE_BUSY이면 `"review"`로 끝낸다. 오류 메시지 대신 `sqlite_errorcode`를 사용한다. 다른 예외는 그대로 전파한다. 대기, 재시도, 명시적 트랜잭션, 연결 종료는 하지 않는다.

테스트는 SQL의 첫 단어와 실행 순서를 확인한다. SQL 앞에 주석이나 WITH를 붙이지 말고 값은 매개변수로 전달한다. `cursor.rowcount`는 해당 문장의 변경 행 수다. `db.total_changes`는 연결의 누적 변경 수다.

### 입력과 기대 출력

아래 A와 B는 서로 다른 64자리 소문자 16진수 키를 줄여 쓴 것이다. 요청은 모두 같은 주문의 버전 7을 확인했다.

| 시도 | 이전 (revision, owner) | 결과 | 이후 | 변경 수 |
| --- | --- | --- | --- | ---: |
| A 최초 | (7, NULL) | created | (8, A) | 1 |
| B 경쟁 | (8, A) | review | (8, A) | 0 |
| A 응답 유실 후 재전송 | (8, A) | replayed | (8, A) | 0 |
| 별도 사례에서 A 재전송 | (9, A) | review | (9, A) | 0 |
| 별도 사례에서 잠금 중 | (7, NULL) | review | (7, NULL) | 0 |

## 2. audit_reservations(rows) → Audit

먼저 `validate_observations(rows)`를 호출한다. 빈 입력, 중복 이벤트 ID, 잘못된 자료형 등은 ValueError를 전파한다. 같은 요청 키로 재전송한 별개 이벤트는 모두 센다. 각 행은 독립적으로 판단하므로 입력 순서는 결과에 영향이 없다.

`Observation(event, intent, expected, actual, before, after, writes)`에서 expected는 실행 전에 정한 기대 결과, actual은 함수의 실제 반환값이다. before와 after는 **다른 연결**이 본 원장 상태다. 주문이 없으면 None, 주문이 있고 미접수면 State(버전, None)이다. writes는 해당 호출의 변경 행 수다.

- attempts는 전체 행 수다. created, replayed, review는 **actual** 값별 개수다.
- wrong_status는 actual과 expected가 다른 행 수다.
- wrong_state는 아래 표의 before와 after 중 하나 이상이 어긋난 행 수다. 두 상태가 모두 틀려도 한 행이다.
- wrong_writes는 아래 표의 변경 수와 다른 행 수다. 상태가 같아도 쓰기가 발생할 수 있다.
- violations는 위 세 오류 중 하나 이상이 있는 **서로 다른 이벤트 수**다. 세 오류가 한 행에서 발생하면 각각의 오류 수를 올리되 violations에는 1만 더한다.
- violations가 하나라도 있으면 decision은 `"stop"`, 없으면 `"consistent"`다. release_evidence는 항상 False다.

표에서 v는 intent.revision, k는 intent.key다. 상태와 변경 수는 반드시 **expected**를 기준으로 비교한다.

| expected | before | after | writes |
| --- | --- | --- | ---: |
| created | State(v, None) | State(v+1, k) | 1 |
| replayed | State(v+1, k) | State(v+1, k) | 0 |
| review | 제한 없음 | before와 동일 | 0 |

[reservation_demo.sample()](reservation_demo.py)의 세 행은 위 예시의 첫 세 시도다. 기대 출력은 다음과 같다.

```python
Audit(
    attempts=3,
    created=1,
    replayed=1,
    review=1,
    wrong_status=0,
    wrong_state=0,
    wrong_writes=0,
    violations=0,
    decision="consistent",
    release_evidence=False,
)
```

## 3. 직접 작성할 테스트 두 개

1. 응답 유실 후 다른 연결에서 재전송한다. `example()`과 `with sandbox() as (a, b)`를 사용한다. `seed(a, request.binding, State(7, None))`로 준비하고 A에서 성공한 요청을 B에서 그대로 재전송한다. 두 반환값, 최종 버전과 owner, 각 연결의 변경 수 차이를 검사한다. 준비용 쓰기는 제외한다.
2. `sample()`의 세 번째 행을 dataclasses.replace로 복사해 writes만 1로 바꾼다. 최종 상태와 응답은 그대로다. 잘못된 쓰기 1건만 잡히고 violations가 1이며 중단 판정인지 검사한다. 배포 근거도 확인한다.

## 4. 검증

```bash
uv run --frozen pytest -q labs/64_reservation/test_reservation_contract.py -k test_reserve
uv run --frozen pytest -q labs/64_reservation/test_reservation_contract.py -k test_audit
uv run --frozen python labs/64_reservation/reservation_demo.py --replay --check
uv run --frozen pytest -q labs/64_reservation
uv run --frozen ruff check labs/64_reservation
uv run --frozen ruff format --check labs/64_reservation
```

준비 36개, 제공 54개, 직접 작성 2개로 **92개** 모두 기본 CI에 포함한다. 함수별 검사 뒤 전체 테스트를 실행하면 두 모델 재생과 직접 작성한 테스트도 실행된다.

| 고정 입력 | 시나리오 | 시도 | created 기대 | replayed 기대 | review 기대 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0.5B | 15 | 19 | 2 | 2 | 15 |
| 1.5B | 150 | 190 | 20 | 20 | 150 |

한 신청마다 두 경쟁 순서에서 각각 세 번 시도한다. 버전 변경, 기존 접수, 주문 누락, 쓰기 잠금, 오래된 키에 한 번씩, 실습 63의 여덟 검토 사유에 한 번씩 시도한다. 시나리오마다 원장을 초기화한다. 별도 스레드 동시 실행 검사는 이 표에서 제외한다. 수치는 합성 시나리오의 기대값이다. 실제 환불이나 운영 DB의 동시성 보장으로 확대 해석하지 않는다.

## 통합 결과

[제출한 두 함수와 직접 작성한 테스트](https://github.com/sokldjs554/rule-replay/commit/54d0b4151568a61ca50209fb34a1a1d5b4df4368)를 그대로 반영했다. [프로젝트 모듈](../../src/rule_replay/experiments/reservation.py)과 실습에서 같은 코드를 사용한다. [검증 기록](../../docs/verification.md#실습-64-접수-검증-결과) · [중복 방지 화면](https://rule-replay-showcase.ykh13571.chatgpt.site/#reservation)

실제 두 스레드가 같은 버전에서 출발하는 실험은 아래 명령으로 재현한다. 다른 키와 같은 키로 각각 100회 진행한다. 매 회차에 저장 한 건과 잠금 해제 후 재전송의 추가 쓰기 0건을 확인한다. 같은 키로 동시에 접수하면 처리 순서에 따라 나중 요청이 검토 또는 기존 접수 확인으로 끝날 수 있다.

```bash
uv run --frozen python labs/64_reservation/reservation_race.py --rounds 100
uv run --frozen python -m rule_replay.experiments.reservation_report
```
