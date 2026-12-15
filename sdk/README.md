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

기본값은 로컬 commerce 샌드박스다. 새 판본·추적·평가 API에서 RR_READ_TOKEN, RR_EVALUATE_TOKEN, RR_APPROVE_TOKEN 중 하나라도 서버 환경에 지정하면 해당 API는 Bearer 인증을 요구한다. 읽기는 모든 등록 토큰에 허용하며, 등록·추적·평가는 EVALUATE, 데이터 사용 확인·중지·제외는 APPROVE가 필요하다. 이 설정은 기존 샌드박스 화면의 사용자 인증을 제공하지 않는다. 웹의 버전 관리 화면과 기본 예제는 토큰을 사용하지 않는 로컬 시연용이다. 기본 요청 한도는 서버 프로세스당 분당 600회이고 RR_REGISTRY_RPM으로 조정한다.
