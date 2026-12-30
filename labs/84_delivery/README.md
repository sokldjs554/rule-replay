# 실습 84 · 채팅 재조회와 중복 발송

채팅을 새로 읽었을 때 같은 문구가 두 번 보인다. 기존 메시지를 다시 조회한 것인지, 새 메시지가 두 개 저장된 것인지 판정하자. [로컬 콘솔](../../docs/sendbird.md)은 전송 직후 한 번씩만 확인한다. 이 과제는 여러 번 수집한 기록을 종합하는 단계다. 계정과 토큰은 필요 없다.

## 직접 작성할 파일

- `chat_delivery.py`의 `assess(rows)`를 구현한다.
- `test_chat_custom.py`의 두 테스트를 직접 작성한다. 첫 테스트는 충돌과 중복이 겹쳤을 때 우선순위와 집계를, 두 번째는 답변 또는 질문만 있을 때 순서 독립성을 확인한다. 다른 파일은 수정할 필요가 없다.

## 입력과 출력

`rows`는 한 채널의 한 대화 차례에 속한 `Observation(role, message_id)`의 튜플이다. 순서는 임의이고 빈 튜플도 유효하다. 역할은 문자열 `buyer` 또는 `agent`, ID는 양의 정수다. 불리언, 실수, 문자열 ID는 허용하지 않는다. 튜플, 원소, 필드 중 하나라도 형식이 다르면 `ValueError`를 발생시킨다.

`Delivery(status, buyer, agent, repeated)`를 반환한다. `buyer`와 `agent`에는 각 역할에서 확인한 서로 다른 ID 개수를 담는다. `repeated`는 동일한 역할과 ID 쌍을 처음 본 뒤 추가로 관측한 횟수의 합이다. 충돌한 ID도 각 역할에 각각 집계한다. 입력 순서와 관계없이 전체 집계를 반환한다.

다음 중 처음 해당하는 상태를 선택한다.

1. `conflict` — 같은 ID를 두 역할에서 관측했다.
2. `duplicate` — 어느 한 역할이라도 서로 다른 ID가 두 개 이상이다.
3. `incomplete` — 질문이나 답변이 없다.
4. `confirmed` — 질문과 답변을 각각 한 개씩 확인했다.

| 관측 순서 | 기대 결과 |
|---|---|
| buyer 31, agent 40, buyer 31 | `Delivery("confirmed", 1, 1, 1)` |
| buyer 31, agent 40, agent 41 | `Delivery("duplicate", 1, 2, 0)` |
| buyer 31, agent 31 | `Delivery("conflict", 1, 1, 0)` |

`confirmed`가 의미하는 범위는 메시지 저장에 한정된다. 수신자의 읽음이나 반품 접수 성공은 따로 판단한다.

## 저장소 루트에서 실행

```bash
uv run --frozen python labs/84_delivery/chat_demo.py
uv run --frozen pytest -q labs/84_delivery/test_chat_setup.py
```

구현 후 아래 명령으로 예제와 전체 실습을 확인한다. 작성 전에는 미구현 오류가 발생한다. 제출 코드 리뷰 후에 실제 모듈과 전체 CI에 연결한다.

```bash
uv run --frozen python labs/84_delivery/chat_demo.py --assess
uv run --frozen pytest -q labs/84_delivery
```
