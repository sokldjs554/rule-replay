# 실습 82 · 알림 재시도와 수신 불확실성

배포 차단 알림을 웹훅으로 보냈다. 전송 제한으로 거절된 경우와 응답을 받기 전에 연결이 끊어진 경우는 다르다. 후자는 이미 채널에 메시지가 도착했을 수도 있다. 중복 발송을 피하면서 일시적 장애에서 복구할 다음 조치를 결정한다.

## 직접 작성할 두 파일

- [alert_policy.py](alert_policy.py)의 `decide(failure: Failure) -> Plan`을 구현한다.
- [test_alert_policy_custom.py](test_alert_policy_custom.py)의 두 테스트를 완성한다. 필요한 import도 직접 추가한다. 마지막 시도의 응답 유실과 60초 경계를 각각 검증한다.

[alert_inputs.py](alert_inputs.py)의 `Failure`와 `Plan`을 그대로 사용한다. 함수는 입력만 읽고 HTTP 요청, DB 변경, 대기, 난수, 시계 조회를 하지 않는다.

## 입력부터 검증하기

입력은 `Failure(attempt, status, retry_after=None)`다. 다음 조건을 하나라도 위반하면 다른 판단에 앞서 `ValueError`를 발생시킨다. 모든 정수 필드는 bool과 실수를 허용하지 않는다.

| 필드 | 의미와 허용 범위 |
|---|---|
| attempt | 방금 끝난 시도 번호. 첫 전송을 포함해 1~4의 정수 |
| status | 응답이 없으면 None, 응답이 있으면 100~599의 정수 |
| retry_after | 헤더를 초로 변환한 값. None 또는 0 이상의 정수. status가 None이면 반드시 None |

워커가 HTTP 200과 응답 본문 `ok`를 모두 확인한 성공 사례는 이 함수에 전달하지 않는다. 따라서 입력에 200이 들어온 경우에도 수신이 확정되지 않았다. `retry_after`가 60을 넘는 경우도 입력 자체는 유효하다.

## 결정 규칙

검증을 마친 뒤 아래 순서로 첫 번째 해당 규칙을 적용한다. 이 프로젝트에서 합성 알림에 적용하는 정책이다.

1. HTTP 응답이 없거나 200~299이면 `Plan("review")`다. 마지막 시도여도 수신 여부 확인이 우선이다.
2. 나머지 상태 중 429와 503만 재시도 후보로 인정한다. 나머지는 `Plan("stop")`이다.
3. 후보라도 이미 4회 시도했거나 서버가 60초를 초과하는 대기를 요청했다면 `Plan("stop")`이다. 시간을 60초로 잘라 조기 발송하지 않는다.
4. 나머지는 `Plan("retry", delay)`다. 기본 대기 시간은 시도 1·2·3회에 각각 2·4·8초다. 서버가 더 긴 대기 시간을 지정했으면 그 시간을 사용한다. `delay`는 다음 시도까지의 정수 초다. review와 stop은 delay가 None이다.

| 입력 | 기대 출력 |
|---|---|
| `Failure(1, 429, 7)` | `Plan("retry", 7)` |
| `Failure(3, 503)` | `Plan("retry", 8)` |
| `Failure(4, 429, 2)` | `Plan("stop")` |
| `Failure(1, 403)` | `Plan("stop")` |
| `Failure(1, None)` 또는 `Failure(1, 200)` | `Plan("review")` |
| `Failure(True, 429)` | `ValueError` |

## 저장소 루트에서 실행

네트워크 연결이나 Slack 키 없이 실습할 수 있다. 가상환경은 먼저 준비한다.

```bash
uv sync --frozen
uv run --frozen python labs/82_alerts/alert_demo.py
uv run --frozen pytest -q labs/82_alerts/test_alert_setup.py
```

구현 전 전체 실습 테스트는 준비 1개만 통과하고 38개가 미구현으로 실패한다. 기본 CI에는 준비 검사만 포함했다. 구현 후 아래 명령으로 계약 테스트 36개와 직접 작성한 테스트 2개까지 총 39개를 확인한다.

```bash
uv run --frozen python labs/82_alerts/alert_demo.py --decide
uv run --frozen pytest -q labs/82_alerts
uv run --frozen ruff check labs/82_alerts
uv run --frozen ruff format --check labs/82_alerts
```

현재 워커는 한 번만 발송하며 미확정 결과는 보류한다. 제출 검토 후 재시도 시각 저장, 워커 재시작 후 처리, 중복 방지와 함께 실제 전송 경로에 연결한다.
