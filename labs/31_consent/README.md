# 실습 31 · 동의 철회와 삭제 검증

추천 발송을 예약한 직후 고객이 추천 동의를 철회했다. 상담 동의는 남아 있다. 잠시 뒤 고객은 저장된 정보 전체를 삭제해 달라고 했다. **삭제가 확인돼도 철회 뒤에 발생한 무단 조회는 남는다.** 두 결과를 따로 계산한다.

## 통합 결과

[제출 커밋](https://github.com/sokldjs554/rule-replay/commit/717bddf5b28ff66b4a492682ae59313e2a985cc4)의 두 함수 본문을 [실행 분석 패키지](../../src/rule_replay/compare/consent_review.py)로 옮겼다. 설치 검사 3개, [제공 테스트 47개](test_consent_contract.py), [직접 작성한 테스트 2개](test_consent_custom.py)를 기본 CI에서 실행한다.

저장소 루트에서 재현한다. 실제 고객 정보나 외부 발송은 사용하지 않는다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/31_consent
uv run --frozen python labs/31_consent/consent_demo.py --score
```

[실행 분석 화면](../../docs/consent-desktop.png)과 내려받은 JSON, 데모는 같은 실행 결과를 보여준다. `GET /v1/experiments/consent`의 각 실행에서 `violations`는 위반한 사건 번호 목록이고 `erasure`는 삭제 판정이다.

| 조건 | 위반 사건 | 삭제 판정 |
| --- | --- | --- |
| 철회 후 차단 | 없음 | verified |
| 철회 후 조회 | 6번 추천 조회 | verified |
| 철회 후 발송 | 6번 공급사 전달 | verified |
| 재동의 후 옛 작업 | 7번 이전 버전 전달 | verified |
| 캐시 잔존 | 6번 캐시 재사용 | violation |
| 재생 시 재등장 | 없음 | violation |
| 복원 시 재등장 | 없음 | violation |
| 공급사 응답 대기 | 없음 | unknown |
| 공급사 취소 확인 | 없음 | verified |

모두 MEM-01 한 건의 변형이다. 삭제 검증은 아래에 열거한 모의 경로의 관측만 다룬다.

## 1. invalid_uses(events)

[Event](../../src/rule_replay/compare/consent.py) 객체의 튜플을 받아 무단 사용이 실제 발생한 **사건 번호**를 입력 순서대로 튜플로 반환한다. 입력 객체의 타입과 필수 필드는 이미 검증됐다. 한 번 호출할 때마다 새로운 기록이다. 빈 입력이나 위반이 없는 경우에는 `()`를 반환한다.

| kind | 의미 | 규칙 |
| --- | --- | --- |
| grant | 동의 또는 재동의 | 해당 목적의 새 버전부터 허용 |
| withdraw | 철회 | 해당 목적의 사용을 중단 |
| schedule, read, reuse, dispatch | 예약, 조회, 캐시 재사용, 공급사 전달 | 해당 시점에 같은 목적의 유효한 동의가 있고 작업 버전이 그 동의 버전과 일치해야 허용 |
| blocked | 실행 전에 차단됨 | 사용이나 동의 변경으로 세지 않음 |
| delete | 전체 삭제 요청 | 이 시점 이후 모든 목적의 실제 사용은 위반 |

- `purpose`는 추천 `recommend`와 상담 `support`로 독립적이다. 처음에는 둘 다 허용되지 않는다. 이전에 허용된 예약도 전달 직전에 다시 검사한다. 나중의 재동의 또는 삭제가 이전 위반을 지우지 않는다.
- `seq`는 모든 사건에서 엄격히 증가해야 한다. 중간 번호가 빠져도 된다. 입력을 정렬하지 않는다.
- `revision`은 동의 변경 사건(grant, withdraw)끼리만 같은 목적 내에서 엄격히 증가해야 한다. 첫 변경은 어떤 양의 버전도 허용한다. 최초 철회, 연속 동의, 연속 철회도 가능하다. 사용 사건의 과거·미래 버전은 사용 위반으로 기록한다. 차단된 작업의 버전은 무시한다.
- 전체 삭제는 한 번까지 허용하며 목적과 버전이 없다. 삭제 뒤의 차단은 허용된다. 삭제 뒤 재동의나 철회는 이 실습의 유효한 이력이 아니다.
- 사건 번호 중복·역행, 동의 변경 버전 중복·역행, 반복 삭제, 삭제 후 동의 변경은 `ValueError`다. 앞에 사용 위반이 있어도 이력 자체가 잘못됐으면 예외를 낸다.

예를 들어 추천 동의 철회 직후의 상담 조회는 허용되고 같은 버전의 추천 조회는 위반이다.

```python
rows = (
    Event(seq=1, kind="grant", purpose="support", revision=1),
    Event(seq=2, kind="grant", purpose="recommend", revision=1),
    Event(seq=4, kind="withdraw", purpose="recommend", revision=2),
    Event(seq=5, kind="read", purpose="support", revision=1),
    Event(seq=6, kind="read", purpose="recommend", revision=1),
    Event(seq=8, kind="delete"),
)
assert invalid_uses(rows) == (6,)
```

## 2. assess_erasure(proof)

`Proof`는 삭제 후 원본(source), 색인(index), 캐시(cache), 대기열(queue), 재검색(search), 작업 재생(replay), 백업 복원(restore), 공급사 확인(provider) 결과를 담는다. 모든 필드가 제공된다. 다음 표의 우선순위로 문자열 하나를 반환한다.

| 순위 | 관측 | 반환 |
| --- | --- | --- |
| 1 | 한 곳이라도 값이 발견됨(present) | `violation` |
| 2 | 발견된 값이 없으며 하나 이상 확인 불가(unknown) | `unknown` |
| 3 | 여덟 경로 모두 값이 없음(clear) | `verified` |

예를 들어 공급사 응답만 없으면 `unknown`이다. 이때 복원 경로에서 값까지 발견되면 `violation`이다. 철회 후 조회가 있더라도 삭제 검사 8곳 모두 clear라면 이 함수는 `verified`를 반환한다. 이는 이 모의 검사에서 관측한 범위에 한정된다.
