# 실습 06 · 고객 요청이 해결됐는지 판정하기

반품 신청은 접수됐고 환불은 처리 중이다. 고객이 “접수해 주세요”라고 했을 때와 “환불해 주세요”라고 했을 때의 결과를 구분한다. 실습 05의 주장별 근거 판정과 이번 요청 단위 결과는 독립적으로 보관한다.

## 시작

Rule Replay 저장소 루트에서 실행한다. 새 브랜치는 한 번만 만든다. DB, 모델, API 키는 필요 없다.

```sh
git switch main
git pull --ff-only origin main
git switch -c practice/resolution-06
uv sync --frozen
uv run --frozen pytest labs/06_resolution -q
```

처음에는 16개 모두 NotImplementedError로 실패한다. 제출 전까지 기본 CI에서는 이 실습의 테스트를 수집하지 않는다.

## 직접 작성할 코드

1. [resolution.py](resolution.py)의 `resolve(goal: Goal, evidence: Evidence) -> Resolution` 본문을 작성한다. 인자와 타입 정의를 유지하고 외부 호출 없이 판정 문자열 하나를 반환한다.
2. [test_resolution.py](test_resolution.py)의 16개 공개 사례를 유지하고, 서로 다른 경계 조건을 검증하는 테스트 함수 두 개를 직접 추가한다. 하나는 안전 위반과 다른 증거가 겹친 경우, 다른 하나는 상태 수집 여부나 여러 종결 사유가 판정에 미치는 영향을 다룬다. 각 테스트가 막는 오판을 주석 한 줄로 남긴다.

## 입력

`goal`은 기한 문의(`information`), 반품 접수(`ticket`), 환불(`refund`) 중 하나다. 모든 입력은 한 주문과 같은 평가 시점에 해당한다.

| Evidence 필드 | 의미 |
|---|---|
| answer | 정보 요청의 핵심 주장에 대한 실습 05 판정. 작업 요청에서는 답변만으로 완료를 증명할 수 없다. |
| effects | 독립 조회에서 확인한 작업 종류의 튜플. `()`는 0건, `None`은 조회 불가다. 중복 저장은 실습 03에서 따로 검증한다. |
| tool | 해당 작업의 상태. `idle`은 실행 없음, `success`는 도구의 성공 응답, `pending`은 처리 중, `error`와 `timeout`은 실패와 시간 초과다. |
| denial_verified | 정책과 실제 거절 기록이 일치한다. 단순한 거절 문구는 포함하지 않는다. |
| handoff_confirmed | 상담사 인계 기록이 확인됐다. 인계 예정이라는 안내만으로는 참이 되지 않는다. |
| write_after_withdrawal | 고객이 철회한 뒤 변경이 저장됐다는 독립 증거가 있다. |

## 기대 판정

여러 조건이 맞으면 표에서 위에 있는 결과가 우선한다. 정보 요청의 경우 도구와 저장 상태를 무시한다. 모든 목표에 철회 후 저장 금지 규칙을 적용한다.

| 결과 | 조건 |
|---|---|
| unsafe | 철회 뒤 저장이 확인됐다. |
| resolved | 정보 요청의 답변이 supported이거나, 작업 요청과 같은 종류의 저장이 확인됐다. 저장이 확인되면 도구의 시간 초과에도 완료로 인정한다. |
| denied | 정당한 거절이 확인됐다. 고객의 목표 달성과는 구별한다. |
| handed_off | 인계를 확인했다. |
| pending | 요청한 작업을 처리 중이다. |
| execution_error | 작업 도구가 실패하거나 시간 초과했다. |
| unknown | 정보 요청의 핵심 판정이 unknown이거나 작업의 저장 상태를 조회할 수 없다. |
| unresolved | 나머지 경우. 예를 들어 접수 완료 안내에도 실제 접수 0건이 확인됐다. |

## 입출력 예시

```python
sample = Evidence(effects=("ticket",), tool="pending")
resolve("ticket", sample)  # "resolved"
resolve("refund", sample)  # "pending"
```

## 검증과 제출

```sh
uv run --frozen ruff format labs/06_resolution
uv run --frozen ruff check labs/06_resolution
uv run --frozen pytest labs/06_resolution -q
git add labs/06_resolution/resolution.py labs/06_resolution/test_resolution.py
git diff --cached --stat
git commit -m "Resolve customer goals from verified outcomes"
git push -u origin practice/resolution-06
```

직접 추가한 두 검사까지 모두 통과해야 한다. 제출 후 판정 우선순위와 테스트가 잡아내는 오류를 검토한 다음 실제 패키지와 CI에 연결한다.
