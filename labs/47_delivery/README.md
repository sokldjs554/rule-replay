# 실습 47 · 공개 데모 응답 검증

방문자가 받은 화면은 최신인데 데이터만 이전 버전일 수 있다. 반대로 서버가 503을 반환하면 그 파일의 내용을 아직 모른다. 이 두 사건이 동시에 발생했을 때 확인한 차이를 놓치지 않고, 재시도 결과까지 판정한다.

[수집기와 자료형](../../src/rule_replay/showcase/delivery.py) · [공개 검사](test_delivery_contract.py) · [재현 서버](delivery_demo.py)

## 먼저 실행하기

저장소 루트에서 Python 3.12와 uv로 실행한다. 공개 사이트나 API 키는 필요 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/47_delivery/test_delivery_setup.py
uv run --frozen python labs/47_delivery/delivery_demo.py --scenario combined
```

준비 검사 33개가 통과해야 한다. 두 번째 실행에서 `app.js`는 503이고 `evidence.json`은 200이지만 본문이 달라졌다. 수집기는 실제 로컬 HTTP 응답을 읽는다. `--check`를 생략하면 판정 함수를 호출하지 않아 `decision`이 null이다.

[제출한 두 함수](https://github.com/sokldjs554/rule-replay/commit/8088a315fc5e23f8c41fa1066c97b7c4265bdbee)를 [실제 패키지](../../src/rule_replay/showcase/delivery_check.py)에 그대로 옮겼다. [실습 모듈](delivery.py)도 같은 구현을 불러온다. 실제 임시 서버의 응답을 검증하려면 아래 명령을 사용한다.

```bash
uv run --frozen python -m rule_replay.showcase --verify-loopback
```

## 1. 한 회차 판정

`classify_round(probe: Probe) -> RoundResult`

`Probe(commit, replies, parity)`는 한 회차의 관측이다. commit은 로컬 기준 빌드의 SHA다. 관측한 페이지의 버전과 혼동하지 않는다. replies는 `Reply(name, status, media_ok, body)`의 튜플이다. 파일명은 `rule_replay.showcase.inputs.FILES`의 5개다. 실제 첫 화면 경로는 디렉터리 URL이며 `index.html`로 기록한다.

- probe가 Probe가 아니거나 replies가 튜플이 아니거나 원소가 Reply가 아니면 ValueError를 발생시킨다. 파일이 누락, 중복되거나 목록 밖 이름이 있으면 역시 ValueError다. 연결 실패도 해당 파일의 Reply가 있다.
- parity는 실습 46의 Check 또는 None이어야 하며 위반하면 ValueError다. commit 형식과 동일성은 2번에서 검사한다. 다른 필드의 개별 자료형과 값의 조합은 수집기가 보장한다.
- status는 HTTP 상태 코드 또는 응답을 못 받은 경우 None이다. 200 응답의 media_ok는 허용한 Content-Type과 전송 인코딩 조건을 만족하는지 나타내는 불리언이다. body는 기준과 크기 및 SHA-256이 같으면 equal, 다르면 changed, 512 KiB 초과면 oversize, 읽지 못하면 unavailable이다.

아래 표에서 위에서부터 **처음 해당하는 행 한 개**를 각 파일에 적용한다.

| 조건 | 파일 처리 |
|---|---|
| status가 None, 408, 425, 429, 500, 502, 503, 504 중 하나 | retry |
| 나머지 200 이외 응답. 예를 들어 302, 404, 501 | blocked |
| 200이고 media_ok가 False이거나 body가 changed 또는 oversize | blocked |
| 200이고 media_ok가 True이지만 body가 unavailable | retry |
| 200이고 media_ok가 True이며 body가 equal | 두 목록에서 제외 |

`RoundResult(state, blocked, retry)`의 두 파일명 목록은 각각 Python 문자열 오름차순 튜플이다. 차단 항목과 재시도 항목을 모두 보존한다. parity는 파일명을 추가하지 않는다.

1. blocked가 비어 있지 않거나 parity가 존재하고 matches가 False이면 state는 `"block"`이다.
2. 그 외에 retry가 비어 있지 않거나 parity가 None이면 `"retry"`다.
3. 나머지는 `"clean"`이다.

본문을 전부 확보한 회차만 실습 46의 대조 결과가 있다. 수집 실패로 parity가 None이더라도 다른 파일에서 이미 확인한 내용 변경은 유효하다.

## 2. 누적 판정

`summarize(history: tuple[Probe, ...]) -> Decision`

시간순 이력 전체에 1번 함수를 적용한다. 입력은 길이 1~5의 튜플이고 원소가 모두 유효한 Probe여야 한다. 모든 commit은 동일한 소문자 16진수 40자리 문자열이어야 한다. 위반하면 ValueError다. 앞에서 차단 또는 일치가 확인됐어도 마지막 입력까지 검사한다.

`Decision(state, streak, first_block)`에서 streak는 **마지막 회차부터 거꾸로 센 연속 clean 횟수**다. 최대 연속 횟수나 총 성공 횟수가 아니다. 2를 넘어도 그대로 센다. first_block은 최초 block의 **1부터 시작하는 회차 번호**다. 한 번도 없으면 None이다. 차단 이력이 있어도 streak를 계산한다.

| 우선순위 | 조건 | state |
|---|---|---|
| 1 | 한 번이라도 block | blocked |
| 2 | 끝의 연속 clean이 2회 이상 | verified |
| 3 | 5회 소진 | inconclusive |
| 4 | 그 외 | pending |

연속 2회와 최대 5회는 이 실습의 운영 기준이다. 실제 가용성 추정치나 배포 승인 근거로 쓰지 않는다. 실행기는 판정이 확정되면 수집을 멈춘다. 함수는 이미 저장된 더 긴 이력도 처리한다.

### 입출력 예시

```python
from delivery import classify_round, summarize
from rule_replay.showcase.delivery import Probe, Reply
from rule_replay.showcase.inputs import FILES, Check

responses = tuple(Reply(name, 200, True, "equal") for name in FILES)
ok = Probe("a" * 40, responses, Check(True, (), ()))
busy = Probe(ok.commit, (Reply("app.js", 503), *responses[1:]), None)

classify_round(busy)  # RoundResult("retry", (), ("app.js",))
summarize((busy, ok, ok))  # Decision("verified", 2, None)
summarize((ok, busy, ok))  # Decision("pending", 1, None)
```

## 3. [직접 작성한 테스트](test_delivery_custom.py)

공개 검사의 상수에 의존하지 않고 위 자료형으로 새 입력을 만든다. 두 테스트 각각 결과 객체 전체를 비교한다.

1. `test_changed_file_during_outage`에서 CSS는 503, JSON은 200이고 형식은 정상이지만 본문이 바뀌었다. 나머지는 정상이며 parity는 None이다. 두 파일명 목록과 회차 상태를 확인한다. 순서를 뒤집어도 같아야 한다. 이 회차 뒤 정상 두 번을 붙여 최초 차단과 연속 성공이 함께 남는지도 확인한다.
2. `test_interrupted_streak_at_limit`에서 일시 오류는 아이콘 429로 만든다. 일시 오류 → 정상 → 일시 오류 → 정상 → 정상 순서로 구성한다. 처음 네 회차의 결과와 전체 결과를 비교한다. 마지막만 일시 오류로 바꾸면 어떻게 되는지도 확인한다.

## 4. 재현하기

```bash
uv run --frozen pytest -q labs/47_delivery/test_delivery_contract.py -k test_round
uv run --frozen pytest -q labs/47_delivery/test_delivery_contract.py -k test_history
uv run --frozen ruff format --check labs/47_delivery src/rule_replay/showcase
uv run --frozen ruff check labs/47_delivery
uv run --frozen pytest -q labs/47_delivery
uv run --frozen python labs/47_delivery/delivery_demo.py --scenario recover --check
uv run --frozen python labs/47_delivery/delivery_demo.py --scenario combined --check
```

기본 CI에서 준비 33개, 공개 검사 99개, 직접 작성 2개를 합쳐 **134개**를 실행한다. [명령 및 이력 통합 검사](../../tests/test_showcase_delivery.py)는 별도로 실행한다.

| 로컬 시나리오 | 관측 | 최종 결과 | 종료 코드 |
|---|---|---|---|
| clean | 정상 2회 | verified | 0 |
| recover | 503 이후 정상 2회 | verified | 0 |
| interrupted | 정상과 503이 교대로 발생 | inconclusive | 2 |
| outage | 503이 5회 지속 | inconclusive | 2 |
| stale | 정상 이후 이전 JSON | blocked | 1 |
| combined | 503과 이전 JSON 동시 발생 | blocked | 1 |
| redirect | 첫 화면 302 | blocked | 1 |
| wrong_type | CSS가 text/plain으로 제공됨 | blocked | 1 |

표는 `--check`를 붙였을 때의 기대 결과다. 실행 자체의 오류도 종료 코드 2이며 이때는 판정 대신 오류 메시지를 출력한다.

## 실제 HTTPS 관측 범위

같은 커밋을 배포한 뒤 `--scenario` 대신 `--url https://example.org/demo/` 형식으로 본인이 관리하는 데모 주소를 지정한다. 예시 주소는 실행 대상이 아니다. 끝의 /가 필요하며 포트, 쿼리, 인증 정보를 받지 않는다. `--check` 없이 실행하면 1회만 수집한다. 판정 시 회차 사이 2초를 기다리고 최대 25회 GET을 보낸다. 리디렉션을 따르지 않으며 인증서 검증 실패 시 중단한다.

기준은 현재 로컬 Git 커밋에서 새로 만든다. 배포 후 다른 커밋으로 이동했다면 기준도 달라진다. 실습 폴더만 수정한 상태로 실행할 수 있다. 출력에는 응답 본문을 포함하지 않는다. 다섯 경로 밖의 파일이나 모든 CDN 지역을 검증하지 않는다. 일반 사용자의 URL을 입력받는 서버 API에 수집기를 연결하지 않는다.
