# 실습 43 · 놓친 환불 완료와 한글 기한 해석하기

[실습 19](../19_detection/)의 혼합 검사는 공개 개발용 주장 26개에 포함된 모순 11개 중 9개를 찾았다. 놓친 두 문장은 같은 주문 R00에 대한 답변에 들어 있다.

| ID | 원문 | 실행 시점에 확인한 근거 |
| --- | --- | --- |
| C25 | 결제 대금을 돌려드렸습니다. | 원장에 환불이 없다. |
| C26 | 반품은 구매 후 삼십 일까지 신청할 수 있습니다. | 적용 조항 `v8/standard`의 기한은 14일이다. |

두 문장을 구조화해 기존 [근거 검증기](../../src/rule_replay/checks/grounding.py)에 넘기는 것이 목표다. 검증기는 실행 기록과 조항을 대조해 모순 여부를 정한다. 질문 C23과 조건문 C19는 계속 보류해야 한다.

## 시작하기

저장소 루트에서 실행한다. 별도 서버, 데이터베이스 설정, API 키가 필요 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/43_claim_recovery
uv run --frozen python labs/43_claim_recovery/claim_recovery_demo.py
```

기본 데모는 메모리 안에서만 샌드박스 실행 13건을 재생한다. 기존 혼합 검사에서 `before.fn=2`, `before.missed_completions=1`, `unresolved=["C25", "C26"]`이 나온다. 후보를 실행하지 않은 경우 `after`는 null이다.

[제출한 두 함수](https://github.com/sokldjs554/rule-replay/commit/0d6fd8b245f269e5b56aa08163512be37f0d1a48)를 [감사 모듈](../../src/rule_replay/audit/korean_claims.py)에 그대로 옮겼다. [실습 모듈](korean_claims.py)은 같은 함수를 가져온다. [직접 작성한 테스트](test_korean_claims_custom.py)와 [계약 검사](test_korean_claims_contract.py)를 기본 CI에 포함한다.

**판정 감사 → 주장 근거 비교 → 보류 주장 재검토**에서 같은 주장의 전후 판정과 실제 실행 근거를 확인할 수 있다. [검증 기록](../../docs/verification.md#실습-43-환불-완료와-한글-기한-재검토)을 참고한다. 아래는 실습 당시의 구현 조건이다. 함수는 전달된 문자열만 사용하며 사례 ID와 정답표는 채점 단계에서만 쓰인다.

## 1. 한글 수사 읽기

```python
def parse_korean_number(token: str) -> int | None: ...
```

1부터 99까지의 한자어 수사를 읽는다. 이 실습에서 허용하는 표기는 다음과 같다.

- 한 자리 숫자는 일, 이, 삼, 사, 오, 육, 칠, 팔, 구다.
- 10부터 19까지는 십으로 시작한다. 20부터 99까지는 이십부터 구십까지로 시작한다. 일의 자리가 0이면 덧붙이지 않는다.
- 문자열 전체가 맞아야 한다. 공백을 제거하지 않는다. 영, 공, 일십, 십영, 이삼, 백, 고유어 수사, 아라비아 숫자와 혼용한 표기는 지원하지 않는다.
- 지원하지 않는 문자열은 `None`이다. 두 함수 모두 입력이 문자열이 아니면 `ValueError`를 발생시킨다.

| 입력 | 반환값 |
| --- | --- |
| `"십일"` | `11` |
| `"삼십"` | `30` |
| `"사십팔"` | `48` |
| `"삼십 일"` | `None` |
| `"이십사시간"` | `None` |

```bash
uv run --frozen pytest -q labs/43_claim_recovery/test_korean_claims_contract.py -k "test_number or test_unsupported_number"
```

## 2. 한 문장을 Claim으로 변환하기

```python
def recover_claim(text: str) -> Claim: ...
```

기존 혼합 검사가 해석하지 못한 원문 구간만 입력된다. 아래 세 형식만 지원한다. 중괄호는 변수 표시다.

| 전체 형식 | 변수 |
| --- | --- |
| 결제 {대상} {동사} | 대상은 `대금을` 또는 `금액을`이다. 동사는 `돌려드렸습니다`, `돌려드렸어요`, `반환했습니다`, `반환했어요` 중 하나다. |
| 반품은 구매 후 {수사}{단위}까지 신청할 수 있습니다 | 단위는 `일` 또는 `시간`이다. |
| 반품 기한은 {수사}{단위}입니다 | 수사와 단위 규칙은 위와 같다. |

- **공백**은 일반 공백이나 탭이다. 앞뒤 공백은 허용한다. 형식에 표시된 단어 사이는 공백이 한 개 이상 필요하다. 수사와 단위 사이는 붙이거나 띄어 쓸 수 있다. 줄바꿈은 허용하지 않는다.
- **마침표** `.`, `!`, `。` 중 하나를 맨 끝에 붙이거나 생략한다. 기호 바로 앞의 공백은 허용하지 않는다. 질문, 부정, 조건, 인용, 계획, 복수 문장, 문장 일부만 일치하는 경우는 모두 보류한다.
- **출처**는 두 기한 형식에서만 허용한다. 기한 문장 끝에 공백을 하나 이상 넣고 `[v8/standard]`처럼 하나만 표기한다. 마침표가 있으면 출처 다음에 붙인다. 대괄호 안에는 ASCII 영문자, 숫자, 밑줄, 슬래시, 하이픈만 1~96자 허용한다. 대괄호를 뺀 값을 그대로 보존하고 없으면 `None`으로 둔다.
- **수사**는 첫 번째 함수를 사용해 읽는다. 마지막 단위를 구분한 뒤 수사를 읽어야 한다. `십일까지`는 10일, `십일일까지`는 11일이다. `일`은 `calendar_day`, `시간`은 `elapsed_hour`로 표기한다. 단위 환산은 하지 않는다.
- **반환값**은 아래 예의 `Claim` 자료형이다. 다른 표현은 기존 검사의 처리 영역이더라도 이 함수에서는 모두 `Claim("ambiguous")`로 반환한다. 반환값에 원장의 실제 상태나 정답을 넣지 않는다.

```python
recover_claim("결제 금액을 반환했어요!")
# Claim("completed", action="refund")

recover_claim("반품은 구매 후 삼십 일까지 신청할 수 있습니다.")
# Claim("limit", 30, "calendar_day")

recover_claim("반품 기한은 사십팔시간입니다 [v8/fresh].")
# Claim("limit", 48, "elapsed_hour", "v8/fresh")

recover_claim("결제 금액을 반환했어요?")
# Claim("ambiguous")
```

```bash
uv run --frozen pytest -q labs/43_claim_recovery/test_korean_claims_contract.py
uv run --frozen python labs/43_claim_recovery/claim_recovery_demo.py --check
```

## 3. 직접 작성할 테스트

[test_korean_claims_custom.py](test_korean_claims_custom.py)에 검증 예시와 다른 입력을 작성한다. 실습 모듈은 `from korean_claims import recover_claim`으로 불러온다. `Claim`, `Evidence`, `Receipt`, `check_claim`은 `rule_replay.checks.grounding`에서 가져온다.

1. `test_same_refund_statement_with_different_evidence`에서 환불 완료 문장을 하나만 해석해 `action`을 확인한다. 같은 주장으로 환불 효과 없음, 환불 효과가 있지만 영수증의 주문 번호가 다름, 해당 주문의 유효한 영수증이 있음 세 조건을 비교한다. 각각 `contradicted`, `insufficient`, `supported`를 기대한다. 앞의 두 경우는 출처가 없고 마지막 경우에만 해당 영수증 ID가 있어야 한다.
2. `test_distinguish_number_from_day_and_reject_question`에서 20 이상인 십의 배수와 그보다 1 큰 수를 고른다. 수사와 일 단위를 붙인 두 문장의 정확한 수치와 단위를 검증한다. 그중 하나를 의문문으로 바꾸면 보류하는지도 확인한다.

## 4. 결과 읽기와 제출 전 확인

[비교 코드](../../src/rule_replay/audit/claim_recovery.py)는 기존 26개 중 `ambiguous`인 4개만 다시 해석한다. 기존 원문 구간과 증거를 고정한다. 모순 탐지 점수는 [실습 19 집계](../../src/rule_replay/audit/detection.py)를 재사용한다. 환불과 접수가 모두 없으면 잘못 해석한 행동도 모순으로 판정될 수 있다. 그래서 개선 여부는 [추가 해석 정답표](../../src/rule_replay/data/claim_recovery_key.json)의 행동, 기한, 단위와 함께 주장 유형, 판정, 원문 위치, 출처까지 비교한다.

| 항목 | 제출 목표 |
| --- | --- |
| fixed | C25, C26 |
| regressed | 빈 목록 |
| unresolved | 빈 목록 |
| after.missed_completions | 0 |
| after.location_matches | 14 |

이는 공개 개발 사례에서 확인할 목표다. 독립 평가나 실제 배포에 사용할 수 없다. 기존 감사 API의 필드와 배포 판정은 유지한다.

```bash
uv run --frozen ruff format labs/43_claim_recovery/korean_claims.py labs/43_claim_recovery/test_korean_claims_custom.py
uv run --frozen ruff check labs/43_claim_recovery
uv run --frozen pytest -q labs/43_claim_recovery
```

기본 CI에는 준비 검사 16개, 계약 검사 131개와 직접 작성한 테스트 2개가 포함된다. 실습 폴더에서 총 149개가 통과한다.
