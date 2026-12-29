# Rule Replay SDK

Python 3.11 이상에서 표준 라이브러리만 사용한다. 저장소 루트에서 다음 명령으로 로컬 서버와 연결한다.

```bash
uv run --no-project --with ./sdk python sdk/example.py
```

예제는 로컬 샌드박스의 합성 입력만 사용한다. 프롬프트와 데이터 판본을 만들고 개발용 사용을 확인한 뒤 effects와 ledger 형식으로 각각 한 건씩 실행한다. 실제 모델을 호출하지 않는다.

요청 재시도 시 같은 키와 처음 전송한 본문을 유지한다. 다시 측정한 span은 다른 입력이다. Client.wait는 대기 제한 시간을 초 단위로 받는다. 실패 상태는 EvaluationError로, HTTP 오류는 상태 코드와 요청 ID를 가진 APIError로 전달한다.

운영 대화, 고객 정보, 토큰을 프롬프트나 사례 ID에 넣지 않는다. SDK는 합성 관측 필드와 제한된 span 이름만 전송한다. 네트워크 주소는 HTTPS 또는 로컬 루프백 HTTP만 허용한다. 선택적 토큰은 Client(token=...)에 주입한다. 읽기, 평가, 사용 확인 권한이 분리된 환경에서는 각 권한에 맞는 클라이언트를 사용한다.

## 호출 규약

- `client.render("demo", dataset_id, "R10")`은 별칭을 조회한 시점의 고정 ID와 문장을 돌려준다. 이후 별칭이 이동해도 기존 추적은 고정 ID에서 복원한다.
- `submit_trace`와 `evaluate`의 key는 요청 종류와 프로젝트 안에서 유일하다. 같은 본문을 재전송하면 같은 작업을 반환한다. 키를 생략하면 호출마다 새 키를 생성한다. 키에는 개인 식별자를 사용하지 않는다.
- `Collector.span`에는 before 또는 after와 run, lookup, decision, tool, observe 중 한 이름만 쓴다. 원문 대화나 도구 인수는 필드에 넣지 않는다. 예외가 난 span이 있으면 채점 결과 대신 실패 상태가 된다.
- HTTP 403은 권한, 409는 판본 또는 요청 충돌, 410은 사용 제외, 422는 입력 오류다. 429에서는 Retry-After 헤더를 확인한다. 로컬 API가 재시작돼 큐에 남은 작업은 같은 키로 evaluate를 다시 호출해 재개한다.

## 접근 범위

[다중 프로젝트 모드](../README.md#여러-프로젝트를-한-db에서-사용하기)에서는 `Client(project="alpha", token=os.environ["RR_ALPHA_KEY"])`처럼 해당 프로젝트의 키를 사용한다. 클라이언트마다 별도로 생성한다. 키는 HTTPS 또는 로컬 루프백을 통해 헤더로만 보낸다.

기본값은 로컬 commerce 샌드박스다. 새 판본·추적·평가 API에서 RR_READ_TOKEN, RR_EVALUATE_TOKEN, RR_APPROVE_TOKEN 중 하나라도 서버 환경에 지정하면 해당 API는 Bearer 인증을 요구한다. 읽기는 모든 등록 토큰에 허용하며, 등록·추적·평가는 EVALUATE, 데이터 사용 확인·중지·제외는 APPROVE가 필요하다. 이 설정은 기존 샌드박스 화면의 사용자 인증을 제공하지 않는다. 기본 예제는 로컬 시연용이다. 웹에서 프로젝트 인증이 필요하면 다중 프로젝트 모드를 사용한다. 기본 레지스트리 요청 한도는 프로젝트별 서버 프로세스당 분당 600회이고 RR_REGISTRY_RPM으로 조정한다.

## Five Whys Agent

Linux에서 Git과 uv를 준비하고 저장소 루트에서 터미널 네 개로 실행한다. API와 워커는 같은 경로의 SQLite 파일 또는 같은 DATABASE_URL을 사용한다.

```sh
# 1. 평가 API
uv sync --frozen
make init
RR_WORKER_MODE=external make api

# 2. 평가 워커
uv run --frozen python -m rule_replay.worker

# 3. 별도 임시 폴더에 고정 커밋을 받고 8811번 포트에서 시작
sh scripts/five-whys.sh

# 4. 세 프로세스가 모두 시작된 후 실행
uv run --no-project --with ./sdk python sdk/five_whys.py
```

시작 스크립트는 임시 폴더 경로를 출력한다. 그 안에 공개 소스 사본, 전용 Python 3.12 환경, 외부 에이전트의 합성 실험 DB가 남는다. 서비스 실행 시 기존 환경 변수와 API 키를 넘기지 않는다. SDK는 루프백의 Desk에 rules 엔진만 요청한다. 429 응답을 받으면 대기하고, 접수가 확인된 작업의 결과가 준비 중이면 다시 조회한다. 응답을 잃어 접수를 확인할 수 없는 POST는 자동으로 다시 보내지 않는다.

`client.desk_cases()`로 질문을 받고 `Desk().investigate(question)`로 실행한다. `client.submit_desk(case, record, key=...)`는 답변과 도구 출력 원문을 보내지 않는다. 이후 공통 evaluate, wait, findings API를 사용한다. Rule Replay URL은 RULE_REPLAY_URL로, 에이전트 포트는 FIVE_WHYS_PORT로 바꿀 수 있다. 인증 사용 시 RR_EVALUATE_TOKEN은 평가 API로만 보낸다.

### 워커 운영

- 기본 inline 모드에서는 서버가 요청 후 한 번 채점한다. 지연 재시도나 서버 재시작 후의 자동 복구에는 위의 워커를 실행한다. `--once`는 처리 가능한 작업을 한 건까지 시도하고 종료한다.
- 워커는 외부 에이전트를 재호출하지 않고 저장된 증거만 평가한다. 일시적 오류는 1초, 2초 후 재시도한다. 최초 시도를 포함해 최대 세 번이다. 작업 처리 권한은 30초 동안 유효하며, 만료된 워커의 결과는 저장하지 않는다.
- GET /v1/evaluations/{id}에서 status, attempt, retry_at(UTC Unix 초), error를 확인한다. 완료 후 /findings에서 matched, mismatch, unverified와 세부 사유를 확인한다. completed는 채점이 끝났다는 뜻이다.

### 독립 검수

```sh
uv run --frozen python -m rule_replay.adapters.desk_review export .cache/whys-review
# 서로 다른 검토자가 A.json과 B.json의 labels를 각각 작성한 뒤 실행한다.
uv run --frozen python -m rule_replay.adapters.desk_review compare .cache/whys-review
```

새 디렉터리에만 생성한다. 각 검토자에게 한 파일씩 전달한다. 질문과 보고서 목록을 보고 labels의 null을 다음 양식으로 바꾼다. 예시는 형식만 보여 준다.

```json
{"reason":"verified","documents":["보고서 ID 1","보고서 ID 2"],"service":null}
```

답변 가능한 비교는 서로 다른 보고서 두 개를 지정한다. 현재 장애 로그까지 필요하면 service는 order-service 또는 mysql이다. 증거 부족은 insufficient_evidence, 범위 밖은 out_of_scope를 사용한다. 두 보류 유형 모두 documents는 빈 배열, service는 null이다. 검토자 간 불일치와 두 사람 모두 초안과 다른 사례를 분리해 출력한다. 누락, 입력 변조, 판본 차이 또는 조정 대상이 있으면 비정상 종료한다. 모든 의견이 일치해도 자동으로 초안을 승인하지 않는다. 도구는 실제 검토자의 신원을 인증하지 않는다.

## 평가 입력 분할 검사

0.3.0부터 `check_splits`로 합성 입력의 가족 ID와 정규화한 질문을 개발 입력 및 기존 예약과 대조한다. `reserve_splits`는 해당 입력을 보정 또는 잠금 분할에만 쓰도록 예약한다. 두 작업 모두 인증이 활성화된 환경에서는 APPROVE 권한이 필요하다.

```python
from rule_replay_sdk import Client

client = Client()
cases = [
    dict(id="CAL-01", family="R10", split="calibration", text="수령 후 ７일 이내인가요?"),
    dict(id="LOCK-01", family="order-42", split="locked", text="수령 후 7일 이내인가요?"),
]
report = client.check_splits(cases)
print(report["groups"])  # 초기 데이터에서 [['CAL-01', 'LOCK-01', 'R10']]
```

- POST /v1/registry/splits/check는 cases 1~500건을 받는다. 각 사례에 고유한 id와 family, split(calibration 또는 locked), text를 지정한다. 같은 가족의 여러 사례는 한 분할에 둘 수 있다. id와 family에는 비식별 합성 코드를 사용한다.
- POST /v1/registry/splits/reserve는 동일한 cases와 검사 결과의 check_id를 받는다. 실제로 등록할 경우에만 `client.reserve_splits(cases, check_id=report["check_id"])`를 호출한다. 누출이 발견되거나 비교 대상이나 정규화 결과가 바뀌면 409로 거절한다. 예시의 입력은 누출이 있어 등록할 수 없다.
- 예약은 추가 전용이다. ID, 가족 ID, 분할, 정규화한 질문의 해시와 검사 식별자를 기록한다. 질문 원문과 정답은 보관하지 않는다. 해시만으로 민감한 내용을 안전하게 보호할 수 없으므로 합성 입력만 사용한다.
- reserved는 분할 위치를 정했다는 뜻이다. 질문 원문은 별도 관리해야 하며 이 API로 정답 승인, 잠금 평가 실행, 배포 승인을 수행할 수 없다.
