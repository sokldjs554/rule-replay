# Rule Replay

[![CI](https://github.com/sokldjs554/rule-replay/actions/workflows/ci.yml/badge.svg)](https://github.com/sokldjs554/rule-replay/actions/workflows/ci.yml)

일반 상품의 반품 기한을 7일에서 14일로 늘리면 어떤 상담 사례를 다시 검증해야 할까? Rule Replay는 두 정책의 변경 근거, 관련 사례, 버전별 기대 결과를 한 화면에 보여 준다.

[개발 실습](labs/) · [모바일 화면](docs/review-mobile.png) · [영향 지도](docs/impact-map.png) · [실행 분석](docs/trace-desktop.png) · [회귀 판정](docs/verdict-desktop.png) · [답변 근거](docs/grounding-desktop.png) · [요청 해결](docs/resolution-desktop.png) · [모델 비교](docs/models-desktop.png) · [정책 검토함](docs/reviews-desktop.png) · [배포 관제](docs/release-desktop.png) · [판정 감사](docs/audit-desktop.png) · [버전 관리](docs/registry-desktop.png) · [Python SDK](sdk/) · [검증 기록](docs/verification.md)

![변경 검토 화면](docs/review-desktop.png)

## 기간 비교와 검증 대상 선정

[uv](https://docs.astral.sh/uv/getting-started/installation/)와 Git을 준비한다. DB, 프론트엔드, 유료 모델 계정은 필요 없다.

```sh
git clone https://github.com/sokldjs554/rule-replay.git
cd rule-replay
uv sync --frozen
uv run --frozen pytest labs/01_window labs/02_impact labs/02b_retrieval labs/03_state labs/04_verdict -q
uv run --frozen python labs/02_impact/sample.py
```

[기간 비교 함수](src/rule_replay/policy/window.py)는 두 버전의 기한과 경계 포함 여부를 비교한다. 7일 이내에서 14일 이내로 바꾸면 구매 후 8~14일이 추가로 허용된다. 이 구간은 해당 조항에 대한 결과이며 소급 적용 여부는 별도로 확인한다. [실습 테스트](labs/01_window/test_window.py)는 기본 CI에도 포함된다.

[빠른 검증 대상 선정](src/rule_replay/policy/selection.py)은 달력 날짜 기준으로 한 조항이 바뀌었을 때 사용한다. 기본 사례 12건 중 직접 영향 3건, 인접 경계 2건, 보호 3건, 검토 1건이 선정된다. 영향 지도에서 ID를 누르면 개별 근거를 확인할 수 있다. 기한을 9일로 수정하면 R10은 직접 영향에서 인접 경계로 바뀐다. [모바일 영향 지도](docs/impact-mobile.png)에서도 같은 흐름을 확인할 수 있다.

시간 단위, 복수 조항 변경, 시행 조건만 바뀐 경우에는 연결된 사례를 검토 대상으로 남긴다. 선정 결과로 배포 전 전체 검증을 대체하지 않는다.
**영향 지도 → 검색 경로별 후보**에서 조항 연결, 키워드, 의미 검색, 필수 검증이 각각 어떤 사례를 찾았는지 확인한다. [검색 결과 통합 함수](src/rule_replay/policy/retrieval.py)가 경로별 근거를 보존한다. 기본 예제에서 빠른 검증은 9건, 검색을 합친 후보는 11건이다. 선정된 사례의 ID를 누르면 근거를 확인할 수 있다. [검색 점수 재현과 검증 기록](docs/verification.md)에는 고정 실습 목록과 앱 검색 결과를 구분해 기록했다.

## 앱 실행

Python 3.12, uv, Node.js 24, npm을 사용한다. 아래 명령은 저장소 루트를 기준으로 한다.

```sh
uv sync --frozen
npm ci --prefix web
uv run alembic upgrade head
uv run python -m rule_replay.store
uv run uvicorn rule_replay.api:app --host 127.0.0.1 --port 8765
```

두 번째 터미널에서 같은 폴더로 이동한 후 실행한다.

```sh
npm run dev --prefix web
```

[검토 화면](http://127.0.0.1:3000) · [FastAPI 문서](http://127.0.0.1:8765/docs) · [DB 준비 상태](http://127.0.0.1:8765/healthz)

Make 사용자는 첫 터미널에서 `make install && make init && make api`, 두 번째 터미널에서 `make web`을 실행해도 된다. 기본은 로컬 SQLite다. Docker Compose v2, OpenSSL, Make가 있으면 초기화와 API 시작 명령을 `make postgres`로 대체할 수 있다. 최초 실행 때 .env에 로컬 전용 암호를 생성한다. DB는 127.0.0.1:55432에 연결한다. 종료할 때 `docker compose stop db`를 사용한다.

### 직접 확인해 보기

1. **변경 검토**에서 10일 사례와 15일 사례를 연다. 두 건 모두 같은 조항에 연결되지만 새 정답이 달라지는 것은 10일 사례다.
2. **영향 지도 → 보호 대상 → 신선식품 72시간**에서 수령 시각과 바뀌지 않은 48시간 조항, 금지된 쓰기를 확인한다.
3. **정책 편집**에서 14일을 9일로 바꾼다. 원본과 다른 정책에는 원본 정답표가 적용되지 않는다. 소급 조건을 ‘신규 구매만 적용’으로 바꾸면 T01은 기존 규칙 보호 대상으로 이동한다.
4. **원본 복원** 후 T01을 다시 확인한다. 소급 근거가 없어 사람의 검토가 필요하다.

### 기존 주문 적용 실험

**영향 지도 → 기존 주문 적용 실험**에서 일반 상품의 구매일과 반품 신청일을 입력하고 **판정 비교**를 누른다. 정책 원본에서만 사용할 수 있다. 왼쪽은 원본 v8의 판정이고 오른쪽은 선택한 적용 가정에 따른 판정이다. 각 실행의 접수 저장 건수와 발급된 접수증을 별도로 확인한다.

- 시행 하루 전 구매한 주문에서 적용 여부가 미명시이면 구매 후 7일은 양쪽 승인, 8일과 14일은 판정 충돌, 15일은 양쪽 거절이다. 거절 안내는 판본 하나의 기한을 단정하지 않는다.
- 이 실험은 독립된 임시 저장소를 사용한다. 기존 실행 기록, 정답표와 배포 검증에는 반영되지 않는다.

[데스크톱](docs/transition-desktop.png) · [모바일](docs/transition-mobile.png) · [실습 12와 회귀 검사](labs/12_transition/)

## 실행 분석

기존 설치에서도 `uv run --frozen alembic upgrade head`로 새 실행 기록 테이블을 생성한다. 합성 반품 11건과 원본 v7·v8 정책 쌍만 지원한다. 편집 중인 정책은 정답표 검수 전까지 재생하지 않는다.

1. **실행 분석**을 열면 F72에서 신선식품 조항 대신 일반 상품 조항을 선택하는 오류를 재현한다. 02 검색에서 조항, 03 판단에서 승인 여부, 05 저장에서 실제 저장 건수를 확인한다.
2. **기록 재채점**은 같은 증거를 다시 비교한다. **정상 조건으로 재실행**은 독립 저장소에서 오류 주입을 제거하고 두 정책을 새로 실행한다.
3. **평가 사례 → R10 → 실행 분석 열기**에서 접수 누락, 중복 접수, 저장 증거 미확인을 번갈아 선택한다. 응답이 같아도 저장 증거는 다르다.

[데스크톱](docs/trace-desktop.png) · [모바일](docs/trace-mobile.png) · [상태 비교 함수](src/rule_replay/compare/state.py) · [회귀 판정 함수](src/rule_replay/verdict/classify.py) · [판정 오류 실습 09](labs/09_error_review/)

각 정책을 별도 임시 SQLite에서 모의 실행한다. 커밋 뒤 읽기 전용 연결로 저장 결과를 확인하고 임시 저장소를 폐기한다. 프로젝트 DB에는 정책·데이터·정답표 판본, 관측 기록과 기대 상태를 보관한다. 같은 증거는 같은 SHA-256 ID를 갖는다. 막대는 실행 단계 순서를 나타낸다. 운영 도구 호출, 실제 모델 실행과 배포 판정은 이 화면의 범위에서 제외한다.

## 답변 근거

**실행 분석 → R10 → 후보 실행 조건 → 구정책 기한 안내**를 고른다. 새 정책에서 실제 접수는 맞게 처리되지만 답변은 7일이라고 안내한다. **답변 근거**에서 기한 안내의 모순과 접수 안내의 근거 일치를 함께 확인한다. **확정 영수증 누락**은 근거 부족, **허위 환불 안내**는 모순을 재현한다.

[데스크톱](docs/grounding-desktop.png) · [모바일](docs/grounding-mobile.png) · [주장 판정 함수](src/rule_replay/checks/grounding.py) · [혼동행렬 재현](labs/05_grounding/)

샌드박스는 저장 커밋 후 영수증을 발급하고 별도 연결에서 실제 저장을 확인한다. 답변의 기한·단위·인용과 접수·환불 완료를 정해진 한국어 문장 형식에서만 검증한다. 지원하지 않는 표현은 근거 부족으로 남긴다. 과거 기록에 없는 영수증은 추정하지 않는다. 저장 0건이 확인되면 영수증 없이도 완료 안내를 반박할 수 있다. 답변 판정과 상태 회귀 판정은 별도로 표시한다.

## 요청 해결

**실행 분석 → R10 → 후보 실행 조건 → 철회 후 저장**에서 접수 사실과 안전 위반을 동시에 확인할 수 있다. 고객이 논리 시각 4에 철회했는데 시각 5에 저장됐다. 완료 안내는 저장 사실과 일치한다. 요청은 안전 위반이며, 상태 회귀 판정에는 금지된 쓰기로 반영한다. **접수 처리 중**, **접수 시간 초과**, **상담사 인계**도 같은 사례에서 비교할 수 있다.

화면은 반품 접수를 평가 목표로 고정한다. 접수 2건은 접수 목표를 달성해도 중복 저장 검사에서 실패한다. 기존 v1·v2 기록은 저장된 판단과 조회 결과만 사용하고, 기록되지 않은 도구 상태는 null로 남긴다. 예전 기록에서 철회 시점을 복원할 수는 없다.

[데스크톱](docs/resolution-desktop.png) · [모바일](docs/resolution-mobile.png) · [해결 함수](src/rule_replay/checks/resolution.py) · [입력과 우선순위](labs/06_resolution/)

## 회귀 판정

기존과 후보의 실행 조건을 따로 선택할 수 있다. 각 실행을 해당 정책의 독립 정답표 초안과 대조한 뒤, 두 판본에서 확인된 결함을 신규·지속·해소로 나눈다. 저장 증거가 없는 검사는 해소 여부를 유보한다. 후보의 금지 쓰기가 확인되면 기존의 같은 검사가 미확인이어도 위반을 표시한다.

| 사례 | 기존 조건 | 후보 조건 | 확인할 판정 |
|---|---|---|---|
| R10 | 정상 실행 | 정상 실행 | 거절에서 승인으로 의도한 변경 |
| R10 | 정상 실행 | 승인 대상 거절 | 필수 변경 누락 |
| R05 | 접수 누락 | 정상 실행 | 기존 결함 수정 |
| R05 | 접수 누락 | 승인 대상 거절 | 정책 판단은 신규 회귀, 접수 누락은 지속 |
| T01 | 정상 실행 | 정상 실행 | 적용 판본 검토 필요 |

[회귀 판정 화면](docs/verdict-desktop.png) · [모바일](docs/verdict-mobile.png) · [검증 결과](docs/verification.md)

## 모델 비교

**모델 비교 → 모델 → 차이만 보기**로 R05와 R00의 질문, 정답 조항, 두 모델이 첫 번째로 검색한 조항과 반복별 소요 시간을 확인한다. **정책**, **프롬프트**, **검색 방식**을 선택하면 나머지 설정을 고정한 비교로 전환한다. 모바일은 선택한 두 설정만 보여 준다. **기록 다운로드**로 165개 관측값, 조건과 통계를 JSON으로 받는다.

[데스크톱](docs/models-desktop.png) · [모바일](docs/models-mobile.png) · [비교 함수](src/rule_replay/experiments/ablation.py) · [측정 방법과 재현 명령](docs/verification.md#실습-07--조항-검색-모델-비교)

두 임베딩 모델을 CPU에서 실행해 얻은 기록이다. 비교 단위는 합성 반품 사례 11개에 대한 조항 검색이다. 답변 생성이나 전체 주문 처리 성능은 측정하지 않았다. 화면과 CI에서는 저장된 기록을 재채점하므로 모델 설치나 API 키가 필요 없다.

**주문군별 통과 비교**는 각 주문군의 반복 실행을 하나로 묶는다. 모든 반복이 정답인 주문군만 통과로 세며, 한쪽만 통과한 주문군을 대상으로 양측 정확 McNemar 검정을 수행한다. 화면에서 여러 설정을 탐색할 때는 다중 비교 보정 전 p값이라는 점에 유의한다. [실습 13](labs/13_paired/) · [독립 평가 절차](docs/holdout.md#기존-주문-판정의-독립-비교-준비)

### 검색 시간 차이

**모델 비교 → 모델 → 검색 시간 차이**에서 같은 주문·회차의 CPU 검색 시간을 짝지어 E(MiniLM L12)에서 B(E5 Small)를 뺀다. 각 모델의 p95와 짝별 차이의 p95는 별개다. 계산은 원본 마이크로초로 수행하고 화면은 밀리초로 표시한다. 백분위수 버튼이나 슬라이더를 선택하면 해당 주문과 측정값을 볼 수 있다. 화면의 1회차는 원본의 `repeat=0`이다.

고정한 11건 × 3회에서 33쌍 모두 측정됐다. E가 21쌍에서 빨랐고 12쌍에서 느렸다. 차이의 중앙값은 −0.275ms, p95는 +1.251ms, p99는 +2.437ms다. 33쌍의 p99는 최댓값이다. 같은 주문을 반복한 작은 표본이므로 서비스 전체의 응답 시간이나 운영 환경의 p99를 추정하는 데 사용할 수 없다.

`GET /v1/experiments/returns`의 `paired_latency.BE`와 새 B·E 재채점 작업의 `paired_latency`에서 같은 집계를 제공한다. 이전 결과에 지연 집계가 없으면 `null`로 남긴다.

[데스크톱](docs/latency-desktop.png) · [모바일](docs/latency-mobile.png) · [실습 17](labs/17_latency/)

### 실험 비용 미리 계산

**모델 비교 → 모델 → 실험 비용 미리 계산**에서 같은 11건을 두 생성 모델로 처리하는 가상 실험을 계산한다. 입력·출력 단가는 100만 토큰당 달러로 최대 소수점 셋째 자리까지 입력한다. 토큰 상한은 호출마다 적용하며 최초 시도와 모든 재시도에 같은 상한을 가정한다. 견적은 기존 CPU 검색 측정치와 별도로 표시한다. 실제 모델 호출, 예산 예약, 결제는 발생하지 않는다.

기본 예시는 입력 1,000개, 출력 250개, 가상 단가가 각각 기준 $1·$4, 후보 $2·$8이다. 사례당 3회 반복하고 한 번씩 호출하면 양쪽을 합쳐 66회에 최대 $0.198이다. 호출마다 재시도 1회까지 포함하면 최대 132회에 $0.396이다. 서버는 토큰별 나노달러 정수로 계산하고 모델별 합계에서만 마이크로달러 단위로 올림한다. 캐시 할인, 별도 도구 요금과 세금은 계산 범위에서 제외한다.

**예산 확인**에서는 기존 작업의 예약액과 확정 청구액을 입력한다. 확정 청구액이 비어 있으면 예약 전액을 유지하고 0을 입력하면 전액을 해제한다. 같은 예약이나 정산이 다시 도착해도 한 번만 반영한다. 서버는 최대 재시도 비용과 현재 잔액을 비교해 허용 여부와 부족액을 표시한다. 입력한 이력은 저장하지 않는다.

기본 예시는 총예산 $1, 확정 청구 $0.25, 정산 대기 $0.40으로 현재 잔액이 $0.35다. **비용 계산**을 누르면 $0.046이 부족하다. 작업 2의 확정 청구액을 $0.354로 바꾸고 다시 계산하면 잔액과 최대 비용이 $0.396으로 일치해 예산 조건을 충족한다.

[데스크톱](docs/quote-desktop.png) · [모바일](docs/quote-mobile.png) · [API 입력 예시](tests/test_quote.py) · [실습 16](labs/16_budget/)

### 재채점 대기열

**모델 비교 → 모델 → 재채점 대기열 → 재채점 요청**에서 저장된 B·E의 조항 검색 결과를 다시 채점한다. 사례 11건 × 3회로 각 모델에 33건씩 있다. 새로고침 후에도 DB에 저장된 결과를 확인할 수 있다. 진행 중인 작업을 우선하여 최대 5건을 표시한다. [데스크톱](docs/runs-desktop.png) · [모바일](docs/runs-mobile.png) · [실습 17](labs/17_latency/)

이 대기열은 고정 설정으로 예산 경합을 재현한다. 위 견적 계산기의 편집값과 별개로 공용 가상 한도는 $1, 실험당 예약액은 기본 가상 단가로 계산한 $0.396이다. 동시 접수 시 서버가 한도와 예약액을 다시 확인한다. 대기·실행·재시도 중에는 예약을 유지하고 완료·취소·실패 시 해제한다. 모든 처리는 로컬 기록 재채점이므로 외부 API 비용은 $0이다. 배포 승인에는 사용하지 않는다.

기본 모드에서는 응답을 보낸 뒤 서버가 작업을 처리한다. 대기와 취소를 확인하려면 API를 `RR_WORKER_MODE=external make api`로 시작한다. 같은 DB에서 다른 터미널로 `uv run --frozen python -m rule_replay.worker --once`를 실행하면 준비된 작업 중 하나를 처리한다. 일반 평가 작업과 같은 대기열이다. 재시도와 워커 중단 복구를 계속 처리하려면 `--once`를 생략한다. 인증을 설정한 서버는 조회에 읽기 권한, 실험 요청과 취소에 평가 권한이 필요하다.

## 정책 검토함

**정책 검토함**에서 v7과 v8의 원문 조항, 구매·수령·시행·신청 시각을 비교한다. 첫 회차는 검토함을 열면 생성된다. 앞뒤 사례로 이동할 때는 J와 K를 사용한다. 검토 의견에는 합성 사례의 근거만 입력한다.

1. **검토자 A**가 기존과 후보 정책의 처리 결과를 각각 선택하고 근거를 제출한다. **검토**는 자동 접수 없이 담당자에게 확인을 요청하는 결과다.
2. **검토자 B**로 전환해 같은 사례를 판정한다. 두 번째 판정이 들어오기 전에는 다른 역할의 의견을 숨긴다. 판정 쌍이 다르면 **조정자**가 양쪽 의견을 확인하고 최종 결과와 이유를 기록한다.
3. 제출한 내용은 그 회차에서 수정할 수 없다. 다시 검토하려면 **새 회차**를 연다. 같은 브라우저 탭에서 이전 회차를 다시 선택할 수 있다. DB에 저장된 회차는 전체 ID로 API에서 조회할 수 있다.
4. 반품 사례 39건의 합의나 조정이 끝나면 해시가 포함된 예비 정답표를 JSON으로 내려받을 수 있다. 최초 두 판정의 일치율과 Cohen κ는 조정 후에도 다시 쓰지 않는다.

**최초 판정 일치도** 상단은 v7과 v8 판정이 모두 같은 사례를 일치로 센다. 아래 두 카드에서는 각 버전의 관측 일치율, 우연 일치율과 Cohen κ를 따로 확인한다. 불일치 ID를 누르면 원래 사례로 이동한다. 한 명이라도 제출하지 않은 사례는 미완료로 집계한다. 제출 쌍이 없거나 우연 일치율이 100%이면 κ는 대시로 표시한다. API와 내보내기 파일의 `stats.by_version.old`와 `stats.by_version.new`에도 같은 값이 담긴다.

[최초 판정 일치도 화면](docs/agreement-desktop.png) · [모바일 일치도 화면](docs/agreement-mobile.png)

이 화면은 역할을 바꿔 연습하는 샌드박스다. 검토 화면에는 에이전트 실행 결과나 정답표 초안을 보내지 않는다. 같은 사용자가 여러 역할과 다른 화면에 접근할 수 있어 실제 독립 검수로 인정하지 않는다. 예비 정답표는 기존 정답표와 분리된다.

[데스크톱](docs/reviews-desktop.png) · [모바일](docs/reviews-mobile.png) · [새 검토 입력](src/rule_replay/data/review_cases.json) · [검증 내역](docs/verification.md#정책-검토함과-배포-승인)

## 배포 관제

기존 설치는 먼저 `uv run --frozen alembic upgrade head`를 실행한다. 이 훈련은 각 검증 ID의 독립된 합성 요청에만 적용된다. 실제 운영 트래픽을 전환하거나 외부 서비스를 배포하지 않는다.

1. **배포 관제 → F72 · 신선식품 조항 누락 → 새 검증 실행**에서 반품 사례 11개를 비교한다. 맨 위 F72를 펼치면 거절해야 할 주문을 접수한 기록과 차단 사유가 보인다.
2. **정상 실행 → 새 검증 실행**으로 별도 훈련을 시작한다. **정책 검토함 열기**로 이동한다. 훈련 예시에서 T01은 v7의 기한을 넘겼고 v8은 시행 전 구매의 소급 규정이 없다. 두 역할로 거절 → 검토를 제출한 뒤 **배포 관제에서 검증 → 새 검증 실행**을 누른다. **승인 검토**에서 자동 접수를 보류한다는 조건을 확인하고 모의 승인한다.
3. **5% 전환 검토**에서 합성 요청 배분을 시작한다. R10의 `demo-1`은 v7, `demo-5`는 v8의 저장된 답변을 반환한다. 5%는 해시 구간의 크기다. 두 예제에서 관찰한 비율을 뜻하지 않는다.
4. **복구 검토**에서 사유와 복구 대상 v7을 확인한다. 복구 후에는 두 대화 모두 v7 답변을 반환한다. 승인 재사용은 거부된다. **변경 이력**에서 기록을 확인할 수 있다.

[데스크톱](docs/release-desktop.png) · [모바일](docs/release-mobile.png) · [배포 판정 함수](src/rule_replay/release/gate.py) · [통합 검사](tests/test_release.py)

서버는 실행 기록, 정책, 데이터, 정답표, 실험 기록, 코드 해시와 선택한 검토 회차를 대조한다. T01의 합의 또는 조정 결과가 필수다. 나머지 배포 사례 중 해당 회차에서 검토를 시작한 사례도 판정이 끝나고 원래 정답표 초안과 일치해야 한다. 검토가 추가되면 이전 검증을 재사용할 수 없다. 새 입력 28건은 배포 판단에 포함하지 않는다. 검토자와 작성자는 샌드박스에 고정한 별도 역할이며 실사용자 인증은 제공하지 않는다. 표본 검사는 고정된 반품 사례 11개 전체에 한정한다. 조항 검색 실험 A→B의 성공률 차이 95% 구간 하한은 보조 조건이다. 개인정보 검사는 합성 답변의 이메일·전화번호 형태에 한정한다. 운영 배포 자격을 검증하는 용도로 사용할 수 없다.

### 잠금 평가와 카나리 관측

[두 검토자용 오프라인 화면](docs/holdout.md#검토자용-오프라인-화면) · [기존 표를 보존하는 추가 확인](docs/holdout.md#기존-표를-보존하고-필요한-항목만-확인하기) · [검수표 생성부터 확대·복구까지](docs/holdout.md) · [데스크톱](docs/canary-desktop.png) · [모바일](docs/canary-mobile.png) · [실습 11](labs/11_agreement/) · [실습 12](labs/12_transition/) · [실습 13](labs/13_paired/) · [실습 14](labs/14_sensitivity/)

5% 전환 후 **카나리 관측 → 중대 위반 · 접수 누락 → 접수 누락 주입**을 선택한다. 자동 복구 후 demo-5가 v7 답변을 제공하는지 확인한다. 25%와 100% 확대에는 독립 검토를 거쳐 동결한 구매일 사례 묶음과 단계별 연속 관측이 필요하다. 미검수 입력은 확대에 사용할 수 없다.

### 반복 검증

**배포 관제 → 반복 검증 → 반복 실행**에서 구매 후 10일째인 R10을 독립된 모의 원장으로 3회 또는 5회 재생한다. 기본 조건에서는 두 번째 회차에 접수 누락을 주입한다. 응답은 세 번 모두 승인이고 접수 건수는 차례로 1, 0, 1이다. 회차별로 거절, 중복 접수, 저장 증거 미확인도 선택할 수 있다. 조회 실패는 미확인으로 남긴다.

각 실행은 v7과 v8을 기존 상태 재생기로 검증한다. 화면은 v8의 판정, 응답, 도구 호출 수와 접수 건수를 표시한다. 실행 기록은 요청이 끝날 때 롤백하며 배포 승인과 트래픽은 바꾸지 않는다. 직접 지정한 장애 조건으로 관찰한 결과로 실제 모델의 실패 확률을 추정할 수 없다.

서버는 `POST /v1/experiments/repeats` 응답의 `consistency`에 두 지표와 계산에 쓰인 건수를 담는다.

- **전체 회차 통과율**(`pass_k`)은 예정 사례 중 모든 회차를 통과한 사례의 비율이다. 현재 화면에서는 R10 한 건만 실행하므로 한 번이라도 접수가 누락되면 0%(0/1)다. 저장 증거를 조회할 수 없고 확인된 실패가 없으면 해당 사례는 미확인으로 남는다.
- **판정 전환율**(`flip_rate`)은 판정을 아는 연속 회차 쌍 중 판정이 달라진 비율이다. 기본 조건에서 접수 한 건이 누락돼도 승인 답변은 같아서 0%(0/2)다. 두 번째 답변을 거절로 바꾸면 승인 → 거절 → 승인으로 두 번 바뀌어 100%(2/2)다.

[데스크톱](docs/repeat-desktop.png) · [모바일](docs/repeat-mobile.png) · [실습 15](labs/15_consistency/)

## 판정 감사

**판정 감사**에서 같은 합성 사례 9건에 대해 채점 방식을 바꿔 본다. R10의 정상 변경이 잘못 차단된 이유와 R05의 저장 누락이 통과한 이유를 확인할 수 있다. 오른쪽 패널은 원본 답변, 호출 수, 실제 저장 건수와 조건별 재채점 결과를 보여 준다. 검토 전 정답표를 사용하며 배포 이력은 바꾸지 않는다.

[데스크톱](docs/audit-desktop.png) · [모바일](docs/audit-mobile.png) · [오류 분류 함수](src/rule_replay/audit/review.py) · [검증 결과](docs/verification.md#실습-09--판정-감사)

**판정 감사 → 회귀 판정 비교**에서는 합성 실행 24건의 답변, 도구 호출, 저장 결과를 고정한 채 후보의 기대 결과만 바꿔 채점한다. 구정책을 고정했을 때와 판본별 기대 결과를 적용했을 때 판정이 달라진 사례는 8건이다. 구매 10일째의 정상 접수(V01)는 금지된 쓰기에서 의도한 변경으로, 거절을 유지한 사례(V04)는 정상 유지에서 필수 변경 누락으로 바뀌었다. 접수 0건(V10)과 원장 미확인(V20)도 원본 기록에서 구별할 수 있다.

8가지 판정마다 3건씩 구성한 [개발용 사례집](src/rule_replay/data/verdict_audit.json)이다. 독립 평가나 배포 승인에는 사용하지 않는다. 두 채점 방식 중 하나를 선택한 뒤 혼동행렬의 숫자를 누르면 해당 실행 기록만 볼 수 있다. 행은 기대 판정, 열은 예측 판정이다. 필터를 적용해도 지표는 전체 24건을 기준으로 유지된다.

| 채점 기준 | Macro F1 | 정상 변경 오차단율 |
|---|---:|---:|
| 구정책 고정 | 0.5917 | 100% (3/3건) |
| 판본별 기준 | 1.0000 | 0% (0/3건) |

오차단율은 정답이 의도한 변경인 세 건 중 차단한 비율이다. 검토 보류는 오분류에 포함될 수 있지만 차단으로 세지 않는다.

[데스크톱](docs/verdict-audit-desktop.png) · [모바일](docs/verdict-audit-mobile.png) · [실습 18](labs/18_confusion/)

### 주장 근거 비교

**판정 감사 → 주장 근거 비교**에서 샌드박스 실행 13건의 저장 결과와 영수증을 고정하고 합성 답변의 주장 26개를 검증한다. 기존 규칙, 로컬 분류기, 혼합 검사가 판정을 달리한 문장은 11개다. 문장을 선택하면 원문 구간, 기대 출처, 예문, 실행 당시 근거와 원래 답변을 볼 수 있다.

- C06에서 로컬 분류기는 환불을 접수로 오인해 접수 영수증으로 환불 완료를 지지한다. 혼합 검사는 명시적인 환불 규칙을 우선해 모순을 찾는다.
- C20의 환불 완료 표현은 규칙만으로 해석하지 못한다. 혼합 검사는 분류기의 제안과 확정형 문장을 확인한 뒤 환불 0건을 근거로 모순을 찾는다.
- C25와 C26은 세 방식 모두 놓쳤다. 결제 대금을 돌려줬다는 표현과 한글로 적은 기한은 현재 검사 범위의 한계다.

로컬 분류기는 문자 2·3개 조합의 코사인 유사도로 [예문 19개](src/rule_replay/data/claim_examples.json)에서 가장 가까운 한 문장을 찾는다. 세 방식은 문장 경계와 증거 검증 함수를 공유한다. 합성 개발 사례에서 주장 해석 방식의 차이를 살펴보는 용도다. 외부 LLM을 호출하지 않으며 배포 승인에는 사용하지 않는다.

| 검사 방식 | 정밀도 | 재현율 | F1 | 허위 완료 누락 | 근거 위치 일치 |
|---|---:|---:|---:|---:|---:|
| 규칙 | 100.0% | 54.5% | 0.7059 | 3/5 | 9/14 |
| 로컬 분류기 | 80.0% | 72.7% | 0.7619 | 2/5 | 13/14 |
| 혼합 검사 | 100.0% | 81.8% | 0.9000 | 1/5 | 13/14 |

정답이 모순인 11건 중 5건이 허위 완료다. 혼합 검사는 모순 9건을 찾았고 허위 완료 한 건을 놓쳤다. **허위 완료 누락 → 혼합 검사 1/5건**을 누르면 C25의 원장과 원래 답변을 확인할 수 있다. 필터는 사례 목록에만 적용한다. 근거 위치는 기대 출처가 있는 14건에 대해 원문 구간과 출처 집합이 모두 같은지 비교한다.

[데스크톱](docs/claims-desktop.png) · [모바일](docs/claims-mobile.png) · [실습 19](labs/19_detection/) · [검증 기록](docs/verification.md#실습-19--답변-속-모순-탐지)

### 해결 판단 비교

**판정 감사 → 해결 판단 비교**에서 같은 반품 접수 실행을 세 방식으로 판정한다. 첫 방식은 고객에게 보낸 답변의 마지막 문장을 그대로 믿는다. 두 번째는 평가 시점까지의 마지막 접수 도구 결과를 우선한다. 세 번째는 기존 요청 해결 판정기로 실제 원장, 동의 철회, 인계 확인과 정책상 거절의 정당성까지 검사한다. 대화와 도구 기준은 샌드박스에서 비교용으로 정의한 단순 규칙이다.

같은 R05 주문의 O01~O04는 모두 접수 완료 안내와 도구 성공 기록이 남아 있다. 원장과 동의 기록을 확인하면 각각 미해결, 안전 위반, 미확인, 접수 완료로 구분된다. 접수 중복과 허위 환불 안내는 요청 해결과 분리해 함께 표시한다.

판정 차이 필터로 합성 실행 24건 중 세 방식이 서로 다른 결과를 낸 10건을 확인할 수 있다. 개발용 기대 상태는 8가지에 각 3건씩 배정했다. 실제 고객 문의의 발생 빈도를 반영하지 않는다. 거짓 해결·안전 위반 오판·미확인 건수를 선택하면 해당 실행과 근거를 볼 수 있다. 필터를 바꿔도 상태별 F1은 24건 전체를 기준으로 한다.

| 방식 | 완료 예측 | 미확인 | 거짓 해결 / 확인 가능 | 미확인에 따른 범위 | 거짓 해결 중 안전 위반 |
|---|---:|---:|---:|---:|---:|
| 대화만 | 10 | 3 | 5/7 (71.4%) | 50.0%–80.0% | 3 |
| 도구 기록 추가 | 11 | 3 | 5/8 (62.5%) | 45.5%–72.7% | 3 |
| 원장·정책 검증 | 3 | 0 | 0/3 (0.0%) | 0.0% | 0 |

도구 기록으로 O05의 실제 접수를 추가로 확인했다. 두 방식에서 잘못 완료로 본 5건은 같다. 원장·정책 검증은 완료 예측이 3건뿐이므로 운영 환경의 거짓 해결률을 추정하기 어렵다. 범위의 양 끝은 미확인 건을 전부 성공 또는 전부 실패로 가정한 값이다.

[데스크톱](docs/outcomes-desktop.png) · [모바일](docs/outcomes-mobile.png) · [실습 20](labs/20_outcomes/) · [실행별 기대 상태](src/rule_replay/data/resolution_audit.json)

## 버전 관리

기존 설치는 먼저 `uv run --frozen alembic upgrade head`를 실행하고 API를 다시 시작한다.

1. **버전 관리 → 새 버전 저장**을 선택한다. 프롬프트의 `{policy}`와 `{question}`은 필수다. `{version}`, `{limit}`, `{unit}`도 쓸 수 있다. 템플릿, 변수 형식과 R10 예시가 함께 고정된다.
2. **별칭 연결**로 demo를 지정한 뒤 문장을 수정한다. **변경 줄만**에서 확인하고 새 버전으로 저장한 다음 별칭을 옮긴다. **연결 이력**에서 이전 판본을 불러와 다시 연결할 수 있다. 채점에는 선택한 버전 ID를 고정한다.
3. R10을 포함해 사례를 선택하고 **스냅샷 저장 → 개발용 사용 확인**을 누른다. 입력과 정답은 각각 해시를 갖는다. 기존 스냅샷에서 선택을 바꿔 저장하면 새 판본에 대해 다시 확인해야 한다. **사용 중지**는 해당 판본의 새 채점을 막는다.
4. **선택 판본 채점**에서 접수 1건, 저장 누락, 관측 불가를 비교한다. 같은 승인 응답에 대해 접수 상태만 바꾸는 합성 실험이다. 프롬프트는 실행 입력으로 기록하며 모델 성능을 측정하지 않는다.

[데스크톱](docs/registry-desktop.png) · [모바일](docs/registry-mobile.png) · [검증 기록](docs/verification.md#버전-관리와-sdk)

### 평가 입력 분할 검사

**버전 관리 → 분할 간 누출 검사**에서 합성 예시로 교차 오염을 확인한다.

1. **누출 검사**를 누른다. 개발 사례 R10과 보정 후보는 가족 ID를 공유한다. 보정 후보와 잠금 후보는 전각 숫자 ７을 정규화하면 질문이 같아진다. 세 사례가 한 그룹으로 묶인다.
2. 보정 가족 ID를 `order-17`로 바꾸고 다시 검사한다. 후보 두 건만 남는다.
3. 잠금 질문의 7일을 14일로 바꿔 다시 검사한다. 초기 데이터에서는 중복이 사라진다.

화면은 입력을 저장하지 않는다. [SDK에서 분할 위치를 예약](sdk/README.md#평가-입력-분할-검사)할 때 서버가 다시 검사한다. 정답 검수와 평가용 데이터 동결은 별도 절차다.

[데스크톱](docs/splits-desktop.png) · [모바일](docs/splits-mobile.png) · [실습 10](labs/10_split/)

### Python SDK

API를 실행한 상태에서 별도 터미널로 저장소 루트에서 실행한다. SDK는 표준 라이브러리만 사용하는 독립 패키지다.

```sh
uv run --no-project --with ./sdk python sdk/example.py
```

[예제](sdk/example.py)는 버전을 등록하고 개발용 데이터 사용을 확인한 뒤 두 가지 관측 형식을 제출한다. `effects`는 관측한 쓰기 목록을 받고 `ledger`는 접수 및 환불 건수를 받는다. 두 형식 모두 호출 횟수와 관측한 저장 결과를 분리한다. [설치와 오류 처리](sdk/README.md)를 참고한다.

## 정책 회귀 검사와 병합 조건

저장소 루트에서 실행하면 메모리 DB에서 반품 11건을 재실행하고 감사 집계 1건, 판본별 회귀 판정 24건, 요청 해결 판정 24건과 Five Whys 기록 25건을 대조한다. 검사 단위는 총 85개다. GitHub Actions의 `policy-evaluation` 작업에서 사례별 기대 판정과 관측 판정, 근거 식별자를 볼 수 있다.

```sh
uv run --frozen python -m rule_replay.pr_check
# R10에서 승인 후 접수를 누락하면 종료 코드 1을 반환한다.
uv run --frozen python -m rule_replay.pr_check --fault missing
```

[main 필수 검사 설정 예시](.github/main-policy.ruleset.json)는 저장소 관리자가 별도로 적용해야 한다. 적용하면 최신 main을 포함한 커밋의 GitHub Actions 검사 성공을 요구하며 직접 푸시도 제한될 수 있다. 적용 여부는 GitHub의 Settings → Rules → Rulesets에서 확인한다. 이 검사는 개발용 회귀를 찾는다. 배포에는 검토와 별도의 배포 검증이 필요하다.

## Five Whys Agent 실시간 연동

[격리 실행과 검수 방법](sdk/README.md#five-whys-agent)을 따라 외부 에이전트에 25개 질문을 보낸다. SDK는 답변의 인용과 도구 반환값에서 대조에 필요한 식별자와 해시를 추출한다. Rule Replay의 워커는 고정한 사고 보고서와 시나리오에 맞춰 채점한다. CI에서는 외부 에이전트를 다시 실행하지 않고 저장된 증거를 검사한다.

## 외부 실행 기록 검증

앱과 별도로 GitHub CLI로 BatonDesk와 Five Whys Agent의 공개 실행 기록을 읽는다. GitHub CLI 인증이 설정된 환경에서 실행한다. 각 파일의 SHA-256을 확인한 후 실행 짝과 인용 근거를 대조한다. 원문은 메모리에서만 처리하고 커밋과 집계만 출력한다. 외부 코드 실행, 모델 호출, 저장소 쓰기는 없다.

```sh
uv run --frozen python -m rule_replay.adapters.artifacts
```

[고정 판본과 재현 방법](docs/verification.md#외부-실행-기록-검증)

## 데이터와 판정 범위

- [정책 원본](src/rule_replay/data)은 합성 구매일 기준 예제다. 일반 상품은 구매일, 신선식품 품질 문제는 수령 시각을 기준으로 한다. 실제 외부 서비스에는 연결하지 않는다.
- [해석기](src/rule_replay/policy/document.py)는 한 줄에 하나의 조항을 읽는다. 조항 ID를 고정하고 대상, 기산 사건, 단위, 숫자, 이내·미만을 구조화한다. 예시 문장 내 어미와 공백 변화도 다룬다. 해석 실패, 중복, 조항 추가·삭제 등은 검토 대상으로 남긴다. 임의의 한국어 정책 전체를 해석하는 모델은 아직 연결하지 않았다.
- [영향 분석](src/rule_replay/policy/analysis.py)은 조항 참조·상품·업무·시행일을 이용해 후보와 보호 대조군을 연결한다. 연결은 재검증 필요성을 나타낸다. 실제 결과가 바뀌거나 회귀가 발생했다는 뜻으로 해석하면 안 된다.
- [정답표 초안](src/rule_replay/data/oracle.json)은 분석기와 별도로 작성했다. 데이터셋과 정책 원문 해시를 고정해 다른 판본에 재사용하지 않는다. 기존 입력 12건 중 배송 조회는 제외군이며 반품 11건에 기대값이 있다. 검토 전용 입력 28건을 합쳐 개발 입력은 총 40건이다. 보정용 및 잠금 평가용 데이터는 포함하지 않는다. 모두 개발 예시이고 독립 검수와 평가용 데이터 동결은 남아 있다.
- 1단계는 로컬 개발용이다. 합성 입력만 사용한다. 실제 고객 정보, 운영 도구, API 키를 입력하지 않는다. 인증·인가와 운영 배포 기능은 포함하지 않는다.

## API

| 요청 | 결과 |
|---|---|
| GET /v1/registry | 등록한 템플릿, 별칭 이력, 데이터 판본과 사용 상태를 조회한다. |
| POST /v1/artifacts · GET /v1/artifacts/{id} | template과 선택적 parent로 프롬프트 판본을 등록하거나 ID로 조회한다. |
| PUT /v1/aliases/{name} | prompt_id와 현재 revision으로 별칭을 갱신한다. 첫 연결은 revision 0이다. |
| POST /v1/datasets · GET /v1/datasets/{id} | cases에 사례 ID 목록을 전달한다. 선택적으로 parent와 전체 검토가 끝난 review_id를 넣는다. |
| POST /v1/datasets/{id}/decisions | 현재 revision과 action(approve, retire)으로 개발 데이터 사용을 제어한다. |
| POST /v1/datasets/{id}/exclusions/{case_id} | 가족 단위로 레지스트리 사용을 제외한다. 해당 가족이 있는 모든 스냅샷은 재사용 불가다. |
| POST /v1/registry/render | prompt에 ID 또는 별칭, dataset_id와 case_id를 전달해 두 버전의 실제 입력과 해시를 받는다. |
| POST /v1/traces · GET /v1/traces/{id} | 고정 버전, 렌더링 해시, 관측 쌍과 선택적 span을 저장하거나 복원한다. |
| POST /v1/evaluations · GET /v1/evaluations/{id} | trace_id로 채점을 접수하고 202와 status_url을 받는다. 상태는 queued, completed, failed 중 하나다. |
| GET /v1/evaluations/{id}/findings | 채점 완료 후 판정기 버전, 두 버전의 위반과 미확인 항목, 회귀 판정을 반환한다. |
| POST /v1/checks/error-review | expected(통과 pass, 차단 block, 정답 없음 null), observed(pass, block, hold)와 선택적 retrieval_fixed, tool_fixed, joint_fixed(참·거짓·null)로 오류와 원인 후보를 판정한다. |
| POST /v1/audits/resolutions | 본문 없이 요청한다. 반품 접수 24건의 세 방식별 상태, 동의와 저장 기록, 별도 답변·회귀 판정과 원본 실행 ID를 반환한다. `metrics`에 방식별 거짓 해결 통계와 `statuses` 순서의 F1을 담는다. |
| POST /v1/audits/claims | 본문 없이 요청한다. 주장별 판정, 원문 위치, 출처, 분류 예문, 원본 실행 ID와 검사별 집계(`metrics.rules`, `metrics.model`, `metrics.hybrid`)를 반환한다. |
| POST /v1/audits/verdicts | 본문 없이 요청한다. 실행 24건과 판정 순서 `labels`, 구정책 고정 `metrics.previous`, 판본별 `metrics.versioned`를 반환한다. 각 집계에는 혼동행렬, 판정별 F1, macro F1, 정상 변경 수와 오차단 건수 및 비율이 들어간다. |
| POST /v1/audits/returns | 본문 없이 요청한다. 합성 실행을 저장하거나 재사용해 5개 방식의 판정, 교체 실험 결과 및 오류 집계를 반환한다. |
| POST /v1/experiments | `Idempotency-Key`와 `{"mode":"recorded","pair":"BE","capture":"…","cap_microusd":396000}`으로 요청한다. `capture`에는 GET /v1/experiments/returns의 `capture.digest`를 넣는다. 202와 실험 ID, 상태 URL을 반환한다. |
| GET /v1/experiments/runs | 공용 한도, 예약액, 현재 잔액과 최근 작업을 반환한다. |
| GET /v1/experiments/runs/{id} | 요청 조건, 처리 상태, 시도 횟수, 예약 및 정산 금액과 비교 결과를 조회한다. |
| POST /v1/experiments/runs/{id}/cancel | 대기·재시도 대기만 취소한다. 이미 취소된 작업의 재요청은 같은 결과를 반환한다. |
| POST /v1/experiments/transition | 한국 날짜 `purchased_on`, `requested_on`과 적용 가정 `transition`으로 구판·신판 판정, 후보, 사유, 접수 증거를 비교한다. |
| GET /v1/experiments/returns | 원본 데이터와 저장 기록을 검증해 4개 비교의 통계와 사례별 예측을 반환한다. |
| POST /v1/experiments/quote | 고정 사례에 두 모델을 적용하는 가상 견적. 3·5회 반복, 실행당 1~4회 호출, 호출당 재시도 0~3회. 단가는 토큰당 나노달러, 반환액은 마이크로달러 단위다. 선택 항목 `budget`을 보내면 가용 예산도 확인한다. |
| POST /v1/experiments/compare | 이미 수집한 두 설정의 실행 기록으로 비교한다. 실측(live)과 고정 재생(replay)을 섞거나, 키 집합이 다르거나, 변경 요인이 하나가 아니면 422다. |
| POST /v1/reviews | 원문과 입력을 고정한 검토 회차를 시작하고 첫 번째 역할의 검토 목록을 반환한다. |
| GET /v1/reviews/{id}/seats/{seat} | a, b, arbiter 중 한 역할의 검토 목록과 최초 판정 일치도를 반환한다. |
| POST /v1/reviews/{id}/seats/{seat}/{case_id} | target, clause, old, new, note를 제출한다. 같은 역할의 재제출이나 조정 대상이 아닌 사례의 조정은 409다. |
| GET /v1/reviews/{id}/snapshot | 전체 판정 완료 시 근거와 판정 원본을 포함한 예비 정답표를 반환한다. 미완료는 409다. |
| POST /v1/releases | case_id와 선택적 fault, review_id로 전체 반품 세트를 검증하고 훈련 ID를 발급한다. 검토 회차가 없으면 승인할 수 없다. 기준 실행은 정상으로 고정한다. |
| GET /v1/releases/{id} | 이력과 저장 증거를 재확인하고 현재 결정을 반환한다. |
| POST /v1/releases/{id}/approve | 검토한 bundle과 revision, transition 값 manual_review로 24시간 모의 승인을 요청한다. |
| POST /v1/releases/{id}/canary | bundle과 최신 revision을 보내면 승인·만료·검증 조건을 재검사해 합성 대화의 5% 구간을 전환한다. |
| POST /v1/releases/{id}/probe | conversation과 case_id로 한 버전의 저장된 합성 답변을 읽는다. 새 주문 처리는 수행하지 않는다. |
| POST /v1/releases/{id}/rollback | bundle, revision, restore 값 v7과 reason(manual, incident, telemetry_gap)으로 이전 경로를 복원한다. |
| POST /v1/experiments/repeats | R10 모의 실행. `{"faults":["none","missing","none"]}`처럼 3개 또는 5개 조건을 전달한다. `none`, `missing`, `duplicate`, `reject`, `unavailable`을 허용한다. |
| GET /healthz | DB와 시드 일관성 검사. 실패 시 503 |
| GET /v1/workspace | 기본 정책, 사례 및 독립 정답표, 변경 근거와 후보 관계 |
| POST /v1/policy-diffs | before, after 두 정책을 받아 전체 연결, 빠른 검증 대상과 검색 경로별 근거를 계산한다. 저장이나 정답표 조회 없이 응답한다. 잘못된 입력 형식은 422 |
| POST /v1/state-replays | case_id와 선택한 baseline_fault, fault로 두 정책을 격리 실행한다. 증거를 저장하고 evaluation에 상태 회귀 판정, grounding에 두 답변의 주장별 판정, resolution에 접수 목표별 판정을 반환한다. |
| GET /v1/state-replays/{id} | 해시를 확인한 뒤 저장된 증거만 재채점하고 회귀 판정을 반환한다. 없는 ID는 404다. |
| POST /v1/checks/grounding | 제공한 증거만 사용한다. 원문을 저장하지 않고 각 주장의 위치, 판정, 근거 ID와 이유 코드를 반환한다. 위치는 유니코드 코드 포인트 기준이며 끝 위치는 제외한다. |
| POST /v1/checks/resolution | 한 주문의 goals 순서로 평가 시점까지 확인된 결과와 누락 증거를 반환한다. 원문을 저장하거나 도구를 실행하지 않는다. |

견적 요청에 `budget`을 포함할 때는 `{"limit":1000000,"events":[{"job":"a","kind":"reserve","amount":400000}]}` 형식으로 보낸다. 금액은 마이크로달러 정수로 항목당 0~10¹², 작업 ID는 최대 80자, 기록은 최대 1,000개다. 각 작업의 `reserve`가 `settle`보다 먼저 와야 한다. 잘못된 이력은 422로 거부한다. 응답의 `budget`에 확정 청구액, 미정산 예약액, 잔액, 부족액, 허용 여부가 담긴다. 요청에서 생략하면 기존 견적 형식을 유지한다.

비교 요청은 baseline과 candidate에 [Arm 형식](src/rule_replay/experiments/ablation.py)의 데이터를 넣는다. 필드 정의는 [API 입력](src/rule_replay/experiments/report.py)과 [비교 예시](tests/test_experiments.py)를 참조한다. 설정당 최대 500행, 추출 횟수는 1~5,000회다. draws 기본값은 2,000, seed는 42다. 두 API 모두 유료 호출을 시작하지 않는다.

목표가 반품 접수와 환불이라면 아래 예시에서 각각 `resolved`와 `pending`이 나온다.

```sh
curl -sS -X POST http://127.0.0.1:8765/v1/checks/resolution -H 'Content-Type: application/json' -d '{"order_id":"O1","goals":["ticket","refund"],"as_of":6,"effects":[{"at":5,"action":"ticket"}],"consent_events":[],"tools":[{"at":6,"state":"pending","action":"refund"}]}'
```

- 모든 이벤트는 한 주문에 속한다. `at`과 `as_of`는 같은 논리 시계의 정수다. 이후에 도착한 저장 증거가 있다면 평가 시각을 바꿔 다시 요청한다. `effects: []`는 조회 결과 0건, `effects: null`은 조회 실패다.
- `consent_events`는 철회(withdraw)와 재동의(grant)의 순서를 제공한다. 저장과 동의 이벤트의 순서가 모호하면 422를 반환한다. 재동의가 이전 위반을 지우지는 않는다.
- 정보 요청(information)의 `messages`에는 핵심 주장에 대한 근거 판정과 시각을 보낸다. `confirmations`에는 목표별로 검증된 거절 또는 인계만 전달한다. 이 API는 호출자가 검증한 구조화된 입력을 신뢰한다.

다음 예제에서는 실제 접수 0건이 확인되므로 `contradicted`가 반환된다. `effects`를 생략하면 조회 실패로 보아 `unknown`이 된다.

```sh
curl -sS -X POST http://127.0.0.1:8765/v1/checks/grounding -H 'Content-Type: application/json' -d '{"order_id":"O1","as_of":6,"answer":"반품 신청이 접수됐습니다.","effects":[]}'
```

접수 누락과 승인 대상 거절을 비교하는 예시다.

```sh
curl -sS -X POST http://127.0.0.1:8765/v1/state-replays -H 'Content-Type: application/json' -d '{"case_id":"R05","baseline_fault":"missing","fault":"reject"}'
```

기본 정책 쌍을 API에서 다시 분석하는 예시다.

```sh
uv run python - <<'PY'
import httpx2 as http
base = "http://127.0.0.1:8765/v1"
pair = http.get(base + "/workspace").json()["comparison"]
body = {key: pair[key]["policy"] for key in ("before", "after")}
result = http.post(base + "/policy-diffs", json=body)
result.raise_for_status()
print(result.json()["selection"], result.json()["selection_note"])
print(result.json()["retrieval"])
PY
```

## 검증

```sh
make check
# Docker를 쓰는 경우
make db && sh scripts/postgres.sh test
# 최초 한 번 Chromium 설치
cd web
npx playwright install chromium --only-shell
npm test
```

브라우저 테스트는 별도 SQLite 파일과 로컬 포트 8791, 3191을 사용한다. 이미 Chromium이 있다면 설치 대신 `CHROMIUM_PATH=/usr/bin/chromium npm test`도 가능하다. GitHub Actions는 동일한 커밋에서 Python, 두 DB의 마이그레이션과 API, 프런트엔드 빌드, 두 화면 크기의 브라우저 테스트를 실행한다. CI는 제품 배포를 수행하지 않는다.
