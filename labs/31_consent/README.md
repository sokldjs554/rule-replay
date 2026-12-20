# 실습 31 · 동의 철회와 삭제 검증

추천 발송을 예약한 직후 고객이 추천 동의를 철회했다. 상담 동의는 남아 있다. 잠시 뒤 고객은 저장된 정보 전체를 삭제해 달라고 했다. **삭제가 확인돼도 철회 뒤에 발생한 무단 조회는 남는다.** 두 결과를 따로 계산한다.

## 시작

저장소 루트에서 실행한다. 외부 계정이나 API 키는 필요 없다.

```bash
git switch main
git pull --ff-only origin main
git switch -c practice/consent-31
uv sync --frozen
uv run --frozen pytest -q labs/31_consent/test_consent_setup.py
uv run --frozen python labs/31_consent/consent_demo.py
```

설치 확인 3개가 통과하고 같은 합성 기록 1건의 실행 9개가 출력된다. [실행 분석 화면](../../docs/consent-desktop.png)에서도 확인할 수 있다. [consent_review.py](consent_review.py)와 [test_consent_custom.py](test_consent_custom.py)만 수정한다. 함수 이름과 인자, 반환 형식을 유지한다.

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

## 3. 직접 작성할 테스트와 제출

[test_consent_custom.py](test_consent_custom.py)에 필요한 import를 추가한다. [제공 테스트](test_consent_contract.py)와 다른 사건 번호를 사용하고 각 테스트에서 기대값을 직접 명시한다.

1. 두 목적에 동의한 뒤 추천만 철회한다. 상담 조회, 추천 재동의, 예전 추천 버전의 캐시 재사용, 최신 추천 버전의 공급사 전달을 넣고 캐시 재사용만 위반인지 검사한다.
2. 철회 후 추천 조회와 전체 삭제가 이어지는 이력과 모든 경로가 clear인 Proof를 만든다. 조회 사건 번호가 남고 삭제 검증은 verified인지 각각 검사한다.

```bash
uv run --frozen ruff format labs/31_consent
uv run --frozen ruff check labs/31_consent
uv run --frozen pytest -q labs/31_consent
uv run --frozen python labs/31_consent/consent_demo.py --score
```

작성 전에는 3개 통과, 미구현으로 49개 실패한다. 완료 목표는 설치 3개, 제공 47개, 직접 작성한 2개까지 총 52개 통과다. 제출 전 기본 CI에는 이 실습의 설치 검사만 포함한다.

```bash
git add labs/31_consent/consent_review.py labs/31_consent/test_consent_custom.py
git diff --cached --stat
git commit -m "Audit consent at time of use and verify deletion evidence"
git push -u origin practice/consent-31
```
