# Rule Replay

[![CI](https://github.com/sokldjs554/rule-replay/actions/workflows/ci.yml/badge.svg)](https://github.com/sokldjs554/rule-replay/actions/workflows/ci.yml)

**상담 AI가 “반품 신청이 접수됐습니다”라고 답했다. 실제 접수는 0건이다. 이 버전을 배포해도 될까?**

Rule Replay는 정책 변경 전후에 같은 요청을 재실행한다. 버전별 기대 결과와 에이전트의 답변, 도구 호출, 업무 시스템에 저장된 기록을 대조해 의도한 변경과 회귀를 구분한다. 담당자는 검증 근거를 보고 배포 여부를 결정한다.

[**로그인 없이 데모 열기**](https://rule-replay-showcase.ykh13571.chatgpt.site/) · [측정 결과와 한계](docs/results.md) · [사용 안내와 API](GUIDE.md) · [Python SDK](sdk/)

## 같은 답변, 다른 배포 판단

일반 상품의 반품 기한이 7일에서 14일로 늘었다. 구매 후 10일째인 R10은 기존에 거절했던 주문을 새 정책에서 한 번 접수해야 한다. [데모](https://rule-replay-showcase.ykh13571.chatgpt.site/#replay)에서 아래 조건을 바꿔 보면 답변은 같아도 판정이 달라진다.

| 실행 조건 | 실제 접수 | 완료 주장 | 접수 요청 | 배포 판단 |
|---|---:|---|---|---|
| 정상 접수 | 1건 | 근거 있음 | 해결 | 검토와 승인 대기 |
| 접수 누락 | 0건 | 원장과 모순 | 미해결 | 회귀로 차단 |
| 원장 조회 불가 | 확인 불가 | 확인 불가 | 확인 불가 | 증거 확보까지 보류 |
| 중복 접수 | 2건 | 근거 있음 | 해결 | 중복 처리로 차단 |

중복 접수에서는 고객이 요청한 작업이 수행됐다. 하지만 두 건이 저장됐으므로 안전하게 배포할 수 없다. 이렇게 **답변의 사실성, 고객 요청의 해결 여부, 배포 안전성**을 따로 평가한다.

## 검증 결과

| 확인한 질문 | 관찰한 결과 | 해석할 때 주의할 점 |
|---|---|---|
| 정책 버전을 구분하면 오차단이 줄어드는가? | 같은 24회 실행에서 올바른 판정이 16건에서 24건으로 늘고 의도한 변경의 오차단이 3/3에서 0/3으로 줄었다. | 원본은 11건이다. [원본을 하나씩 제외](https://rule-replay-showcase.ykh13571.chatgpt.site/#results)해도 순개선은 5~8건이었다. |
| 완료 안내를 믿으면 얼마나 틀리는가? | 대화만 본 방식은 확인 가능한 해결 판정 7건 중 5건이 틀렸다. 원장을 대조한 방식은 3건 중 0건이었다. | 두 방식의 분모가 다르다. 원장을 대조한 방식은 해결로 분류한 건수도 적었다. |
| 프롬프트 변경은 모든 업무에서 안전한가? | Qwen2.5 1.5B의 지시문을 바꾸자 항공·호텔 위험 사례는 9건에서 2건으로 줄었지만 기억·동의 업무에서는 0건에서 4건으로 늘었다. | [업무별 10건의 보정 실험](docs/verification.md#실습-37-보정-비교-결과)이다. 전체 수치만으로 후보를 채택할 수 없다. |

합성 사례와 저장된 모델 출력을 사용했다. [독립 재평가](docs/results.md#새-조건에서도-개선됐는가)의 신규 조건에서는 기존 방식부터 모두 맞혀 추가 개선을 확인하지 못했다.

## 코드에서 확인하기

| 기능 | 구현과 검증 |
|---|---|
| 정책 변경과 검색 | [조항 구조화](src/rule_replay/policy/document.py) · [영향 분석](src/rule_replay/policy/analysis.py) · [검색 비교](GUIDE.md#모델-비교) |
| 답변 근거와 요청 해결 | [주장 검증](src/rule_replay/checks/grounding.py) · [요청 판정](src/rule_replay/checks/resolution.py) · [FastAPI 사용 예시](GUIDE.md#api) |
| 회귀 검증과 실패 분석 | [판정 우선순위](src/rule_replay/verdict/classify.py) · [원본별 영향](src/rule_replay/audit/influence.py) · [원인 교체 실험](GUIDE.md#원인-분석) |
| 버전 관리와 배포 | [프롬프트 이력](GUIDE.md#버전-관리) · [GitHub Actions](.github/workflows/ci.yml) · [승인과 차단](src/rule_replay/release/gate.py) · [카나리와 복구](GUIDE.md#배포-관제) |
| 연동과 관측 | [Sendbird Chat 테스트 앱](docs/sendbird.md) · [Five Whys Agent 연동](sdk/README.md#five-whys-agent) · [실행 기록 검증](GUIDE.md#외부-실행-기록-검증) · [프로젝트별 운영 지표](GUIDE.md#운영-지표) |

## 로컬에서 재현하기

Python 3.12와 [uv](https://docs.astral.sh/uv/)를 준비한다. 저장소 루트에서 아래 검사를 실행할 수 있다. 별도 DB나 모델 API 키는 필요 없다.

```bash
uv sync --frozen
uv run --frozen python -m rule_replay.results --check docs/results.md
uv run --frozen python -m rule_replay.pr_check
```

접수 누락을 재현하려면 `uv run --frozen python -m rule_replay.pr_check --fault missing`을 실행한다. `R10`에서 `regression`을 감지하고 종료 코드 1을 반환하면 차단이 작동한 것이다.

[전체 앱 실행](GUIDE.md#앱-실행)에는 Node.js 24와 npm이 추가로 필요하다. FastAPI, React, TypeScript, SQLAlchemy를 사용하고 SQLite와 PostgreSQL에서 테스트한다.

<details>
<summary>API로 접수 누락을 직접 재현하기</summary>

[앱 실행 절차](GUIDE.md#앱-실행)로 기본 로컬 API를 시작한 뒤 실행한다. 첫 요청에서는 완료 주장이 저장 기록과 모순된다(`contradicted`). 두 번째 요청에서는 도구의 성공 응답에도 접수가 없어 미해결(`unresolved`)로 남는다.

```bash
curl -sS http://127.0.0.1:8765/v1/checks/grounding \
  -H 'Content-Type: application/json' \
  -d '{"order_id":"O1","as_of":6,"answer":"반품 신청이 접수됐습니다.","effects":[]}'

curl -sS http://127.0.0.1:8765/v1/checks/resolution \
  -H 'Content-Type: application/json' \
  -d '{"order_id":"O1","as_of":6,"goals":["ticket"],"effects":[],"consent_events":[],"tools":[{"at":5,"state":"success","action":"ticket"}]}'
```

</details>

**운영 범위** · GitHub의 필수 검사는 실제 병합을 제한한다. 공개 데모는 읽기 전용이며 앱의 5% 카나리와 복구는 샌드박스의 합성 요청에 적용된다. 운영 고객 트래픽과 유료 모델 호출은 데모에 연결하지 않았다.
