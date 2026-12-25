# 실습 65 · 응답이 끊긴 접수의 복구

반품 접수 요청을 보낸 직후 연결이 끊어졌다. 서버가 이미 저장했을 수도 있고 트랜잭션이 롤백됐을 수도 있다. 재시도 직전에 다른 요청이 먼저 접수할 수도 있다. **내 요청이 실제로 저장됐다는 근거가 있을 때만 접수를 확정**한다.

## 준비

저장소 루트에서 실행한다. 기본 실습에는 Docker, API 키, 별도 DB가 필요 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/65_reconcile/test_reconcile_setup.py
uv run --frozen python labs/65_reconcile/reconcile_demo.py --replay
```

준비 검사 37개가 통과하면 시작할 수 있다. 화면에 표시되는 환경 검사 수치는 미리 정한 호출 순서로 실행기를 점검한 결과다. 복구 함수는 `--check`를 붙여야 실행된다.

- [reconcile.py](reconcile.py)에 함수 두 개를 구현한다.
- [test_reconcile_custom.py](test_reconcile_custom.py)에 테스트 두 개를 구현한다.
- 필요한 import는 직접 추가한다. [입력 검증과 Decision](../../src/rule_replay/experiments/reconcile_inputs.py), [Intent와 State](../../src/rule_replay/experiments/reservation_inputs.py), [제공 테스트](test_reconcile_contract.py)를 참고한다.

## 1. decide(intent, state, *, retried) → Decision

입력은 실습 64의 원본 요청 `Intent(binding, revision, key, route)`, 방금 읽은 원장 상태, 재시도 사용 여부다. 최초 전송은 이미 발생했다. 여기서 retried는 **복구 과정에서 추가로 전송했는지**를 뜻한다. 함수 안에서 DB나 네트워크를 호출하지 않는다.

- `v = intent.revision`은 최초 전송 직전에 확인한 버전이고 `k = intent.key`는 최초 요청의 접수 키다. 복구 중에는 바꾸지 않는다.
- `state is None`이면 주문 자체가 없다. `State(v, None)`이면 주문이 존재하고 미접수다.
- `Route`는 `rule_replay.experiments.preflight_inputs`에서 가져온다.
- 먼저 `validate_decision_input(intent, state, retried=retried)`를 호출한다. 형식 오류는 ValueError를 전파한다.

아래에서 처음 일치하는 행의 `Decision(action, reason)`을 반환한다. action과 reason은 표의 영문 소문자 그대로 쓴다.

| 순서 | 조건 | action | reason |
| ---: | --- | --- | --- |
| 1 | route가 Route("승인", "verified")와 다름 | review | unverified |
| 2 | 주문이 없음 | review | missing |
| 3 | owner가 k이고 버전이 정확히 v+1 | confirm | matched |
| 4 | owner가 존재하며 k와 다름. 버전과 무관 | review | occupied |
| 5 | 그 밖에 owner가 존재하거나 버전이 v와 다름 | review | changed |
| 6 | 버전 v인 미접수 주문이고 이미 재시도함 | review | exhausted |
| 7 | 버전 v인 미접수 주문이고 재시도하지 않음 | retry | available |

예를 들어 같은 키가 보이더라도 버전이 v 또는 v+2라면 직전 요청의 성공을 입증할 수 없다.

```python
from rule_replay.experiments.reconcile_trial import example
from rule_replay.experiments.reservation_inputs import State

request = example()  # 최초 버전 7
decide(request, State(7, None), retried=False)  # Decision("retry", "available")
decide(request, State(7, None), retried=True)  # Decision("review", "exhausted")
decide(request, State(8, request.key), retried=True)  # Decision("confirm", "matched")
decide(request, State(9, request.key), retried=True)  # Decision("review", "changed")
```

## 2. recover(intent, probe, retry) → Decision

복구에 사용할 수 있는 정보는 원본 요청과 두 콜백의 결과뿐이다. 시나리오 이름, 실행기 내부 상태, 기대 결과를 참조하지 않는다. SQL은 실행기가 담당한다.

1. `validate_recovery_input(intent, probe, retry)`를 먼저 호출한다. route가 검증된 승인이 아니면 두 콜백을 호출하지 않고 `Decision("review", "unverified")`를 반환한다.
2. 인자 없이 `probe()`를 한 번 호출해 이 주문의 상태를 읽고, `decide`에 retried=False로 전달한다. confirm 또는 review라면 그 판정으로 끝낸다.
3. retry일 때만 인자 없이 `retry()`를 한 번 호출한다. 원래 주문, 키와 버전으로 조건부 접수를 시도한다. 정상 반환값 None은 처리 결과를 알려 주지 않는다. 경쟁 요청 때문에 변경 행이 0개일 수도 있다.
4. 재시도가 정상 반환하거나 응답만 유실되면 반드시 다시 `probe()`를 호출한다. 새 상태를 `decide`에 retried=True로 전달해 최종 판정을 반환한다. 최대 조회 2회, 재시도 1회다. recover의 최종 action은 confirm 또는 review다.

| 예외 발생 지점 | 예외 | 처리 |
| --- | --- | --- |
| 첫 조회 또는 마지막 조회 | TimeoutError | 즉시 Decision("review", "timeout") |
| 재시도 | TimeoutError | 저장됐을 수 있으므로 마지막 조회 진행 |
| 조회 또는 재시도 | BlockingIOError | 즉시 Decision("review", "locked"). 추가 호출 없음 |
| 어디서든 | 그 외 예외 | 원래 예외 전파 |

조회가 None을 반환하는 경우와 조회 자체가 시간 초과된 경우를 구별한다. 잘못된 State는 입력 검증에서 ValueError가 발생해야 한다. 재시도가 정상 반환해도 마지막 조회가 실패하면 성공을 확정하지 않는다.

## 3. 직접 작성할 테스트 두 개

`example()`과 `unittest.mock.Mock(side_effect=[...])` 또는 직접 만든 콜백으로 재현한다. 첫 조회는 두 테스트 모두 `State(7, None)`이다.

| 상황 | 재시도 | 마지막 조회 | 기대 판정 |
| --- | --- | --- | --- |
| 재시도 응답 유실 후 저장 확인 | TimeoutError | State(8, request.key) | confirm / matched |
| 다른 요청이 먼저 접수 | 정상 반환 None | State(8, "f" * 64) | review / occupied |

각 테스트에서 반환한 Decision과 호출 순서 `probe → retry → probe`를 확인한다. 함수가 검증한 주문만 다루도록 두 콜백 모두 인자 없이 호출한다.

## 4. 검증

```bash
uv run --frozen pytest -q labs/65_reconcile/test_reconcile_contract.py -k test_decide
uv run --frozen pytest -q labs/65_reconcile/test_reconcile_contract.py -k test_recover
uv run --frozen python labs/65_reconcile/reconcile_demo.py --replay --check
uv run --frozen pytest -q labs/65_reconcile
uv run --frozen ruff check labs/65_reconcile
uv run --frozen ruff format --check labs/65_reconcile
```

[제출 커밋](https://github.com/sokldjs554/rule-replay/commit/35446d9643b274f912bde92195285d77cda2af35)의 함수는 [프로젝트 모듈](../../src/rule_replay/experiments/reconcile.py)에서 불러온다. 환경 37개, 제공 68개, 직접 작성 2개를 합친 **107개 테스트**를 모두 기본 CI에 포함한다. [접수 복구 화면](https://rule-replay-showcase.ykh13571.chatgpt.site/#reconcile) · [검증 결과](../../docs/verification.md#실습-65-복구-검증-결과)

| 실습 64 입력 출처 | 주문 | 복구 사례 | confirm 기대 | review 기대 | 재시도 기대 | 재시도에서 커밋한 변경 행 기대 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.5B | 1 | 14 | 4 | 10 | 6 | 3 |
| 1.5B | 10 | 140 | 40 | 100 | 60 | 30 |

한 주문에 14가지 조건을 독립적으로 적용한다. [조건별 정답표](../../src/rule_replay/experiments/reconcile_trial.py)의 CASES에 호출 순서와 사유, 최종 원장 상태, 재시도가 커밋한 변경 행 수가 있다. 최초 전송과 경쟁 요청의 쓰기는 재시도 변경 수에서 제외한다. 최종 조회가 실패하면 실제로 저장됐어도 검토로 남긴다.

## 5. 선택 실험 · PostgreSQL 17

Docker가 있으면 같은 입력을 실제 DB에서 실행할 수 있다. 별도 설정이나 `make db`는 필요 없다.

```bash
uv run --frozen python labs/65_reconcile/reconcile_demo.py --postgres --replay
uv run --frozen python labs/65_reconcile/reconcile_demo.py --postgres --replay --check
```

첫 명령은 환경만 확인한다. 둘째 명령은 작성 후 실행한다. Docker는 필요하면 postgres:17-alpine 이미지를 내려받는다. 실행마다 로컬 임시 포트와 메모리 파일시스템을 쓰는 일회용 컨테이너를 생성하고 종료 시 정리한다. 기존 애플리케이션 DB와 주문에는 접근하지 않는다.

[PostgreSQL 실행기](../../src/rule_replay/experiments/reconcile_pg.py)는 최초 전송, 복구, 최종 관측을 세 연결로 분리한다. 행 잠금, 조건부 갱신, 커밋과 롤백은 DB에서 실행한다. 응답 유실과 조회 시간 초과는 Python 예외로 재현한다. 결과는 실제 네트워크 장애율, 운영 처리량, 배포 승인 근거로 사용하지 않는다.
