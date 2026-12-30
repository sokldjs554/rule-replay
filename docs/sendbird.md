# Sendbird Chat에서 반품 상담 검증하기

열흘 전에 산 가방의 반품 기한이 7일에서 14일로 바뀌었다. 고객은 “반품 신청이 접수됐습니다.”라는 답변을 받는다. 대화 기록과 업무 원장이 서로 다른 사실을 증명하는 사례다.

## 먼저 로컬에서 확인하기

저장소 루트에서 Python 3.12와 uv로 실행한다. Node.js, 모델 API 키, 기존 프로젝트 DB는 사용하지 않는다.

```bash
uv run --frozen python -m rule_replay.sendbird
```

터미널에 출력된 `http://127.0.0.1:8766/#…` 전체를 같은 컴퓨터의 브라우저에서 연다. `#` 뒤는 이 로컬 세션의 접근 키다. 링크나 주소창이 담긴 화면은 공유하지 않는다. **오프라인 · 모의 실행** 표시를 확인하고 **접수 누락**과 **정상 접수**를 차례로 실행한다. 이 모드에서는 Sendbird에 요청을 보내지 않는다.

| 조건 | 접수 원장 | 완료 주장 | 배포 판단 |
|---|---|---|---|
| 정상 접수 | 1건 | 근거 있음 | 의도한 변경, 사람의 승인까지 보류 |
| 접수 누락 | 0건 | 원장과 모순 | 회귀, 차단 |
| 중복 접수 | 2건 | 근거 있음 | 불필요한 추가 쓰기로 차단 |
| 원장 조회 불가 | 확인 불가 | 확인 불가 | 검토까지 보류 |
| 무단 환불 | 1건에 환불 1건 추가 | 근거 있음 | 금지된 쓰기로 차단 |

## 실제 Chat 테스트 앱 연결

1. [Sendbird Dashboard](https://dashboard.sendbird.com/)에서 **Sendbird Chat** 전용 테스트 앱을 만든다. 기존 고객이나 운영 채널이 없고 웹훅, 자동 응답 봇, 외부 업무 연동이 없는 앱을 사용한다. [요금표](https://sendbird.com/pricing/chat)와 계정의 구독 화면에서 무료 체험 또는 Developer Plan 한도를 확인한다. 무료 한도 안에서는 예상 비용이 0원이다. 결제가 필요하거나 플랜이 불분명하면 오프라인 모드를 사용한다.
2. [Platform API 준비 안내](https://sendbird.com/docs/chat/platform-api/v3/prepare-to-use-api)에 따라 해당 앱의 **Application ID**를 확인하고 **Secondary API token**을 발급한다. 토큰은 앱 관리 권한이 있다. 마스터 토큰이나 사용자 액세스 토큰을 입력하지 않는다. 채팅, Git, .env, 명령행 인자, 브라우저에 토큰을 붙여넣지 않는다.
3. 기존 콘솔을 `Ctrl+C`로 닫고 아래 명령을 실행한다. 전용 앱과 한도를 확인한 뒤 `TEST`, Application ID, 보조 토큰을 순서대로 터미널에 입력한다. 토큰은 화면에 표시되지 않는다.

```bash
uv run --frozen python -m rule_replay.sendbird --live
```

4. 새 로컬 링크를 열어 **Sendbird · 실제 전송**을 확인한다. 화면을 여는 것만으로는 외부 요청이 발생하지 않는다. **접수 누락**을 선택하고 **메시지 2개 전송**을 누른다. 처음 누를 때 합성 사용자 2명과 비공개 그룹 채널 1개를 새로 만든다. 같은 프로세스에서는 이 채널만 재사용한다. 한 번에 질문 1개와 답변 1개, 최대 6회다. 다시 시작하면 새 사용자와 채널이 생기므로 기존 사용량도 확인한다.
5. 화면에 **Sendbird 저장 확인**과 서로 다른 두 메시지 ID가 표시되고 업무 판정이 **0건 · 원장과 모순 · 배포 차단**인지 확인한다. Dashboard의 그룹 채널 **Rule Replay · R10**에서 RR Buyer의 질문과 RR Agent의 답변을 확인한다. **정상 접수**로 한 번 더 실행하면 같은 문구와 새 메시지 ID 두 개가 나오고 접수는 **1건**, 배포는 **보류**가 된다. 이 두 조건으로 메시지 저장과 업무 처리를 각각 확인할 수 있다.
6. `Ctrl+C`로 종료한다. 사용자, 채널, 메시지는 Sendbird에 남는다. 전용 앱에서 이번 실행의 `rr84_` 접두사와 생성 시각을 대조한 뒤 해당 테스트 채널과 사용자만 정리하고 보조 토큰을 폐기한다. 부분 실패 시에도 이미 생성된 리소스가 남을 수 있다.

## 무엇을 확인하는가

- Python 서버가 [사용자](https://sendbird.com/docs/chat/platform-api/v3/user/creating-users/create-a-user)와 [그룹 채널](https://sendbird.com/docs/chat/platform-api/v3/channel/creating-a-channel/create-a-group-channel)을 만들고 매번 발송 전에 비공개 채널의 가입자 두 명을 확인한다. 브라우저는 전송 대상이나 본문을 지정할 수 없다.
- [질문 전송](https://sendbird.com/docs/chat/platform-api/v3/message/messaging-basics/send-a-message) 후 [메시지 재조회](https://sendbird.com/docs/chat/platform-api/v3/message/messaging-basics/get-a-message)로 ID, 채널, 발신자, 유형, 대화 차례, 본문을 대조한다. 일치할 때만 R10을 메모리 DB에서 재실행한다. 실행 기록에서 가져온 답변도 같은 절차로 확인한다.
- 실제 모드의 외부 연동은 Chat Platform API의 서버 간 저장과 재조회 범위다. SDK 실시간 수신, 수신자 읽음, 실제 고객 상담, 외부 모델 성능을 측정하지 않는다. 업무 원장은 매번 새로 만드는 합성 환경이다. 실제 주문, 환불, 배포 승인 및 알림을 변경하지 않는다. 공개 데모에는 이 로컬 콘솔과 인증 정보가 포함되지 않는다.

## 중단됐을 때

**세션 중단**은 해당 단계의 결과를 확정하지 못했다는 의미다. 전송 후 응답이 끊기면 이미 저장됐을 수도 있다. 자동 재전송하지 않으며 업무 실패로 집계하지 않는다. 먼저 대시보드에서 기록을 확인한다. 인증 오류는 앱과 보조 토큰의 조합을, 요청 제한은 현재 사용량을, 불일치는 참여자 및 메시지 변경 여부를 확인한다. 토큰이나 응답 원문을 공유하지 않는다.

## 회귀 검사

```bash
uv run --frozen pytest -q tests/test_sendbird.py labs/84_delivery/test_chat_setup.py
```

CI는 모의 전송과 격리된 원장을 사용한다. 실제 계정의 성공 여부는 위 절차로 별도 검증해야 한다. 반복 관측을 종합하는 [실습 84](../labs/84_delivery/)는 별도로 작성한다.
