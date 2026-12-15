# 실습 03 · 실행 기록과 외부 시스템 상태 비교

에이전트가 반품을 접수했다고 답해도 실제 접수 기록이 없거나 두 번 저장됐을 수 있다. 이 실습에서는 이미 수집된 합성 증거를 비교한다. 실행할 때마다 바뀌는 ID와 독립 조회 순서는 무시하고, 누락된 증거와 중복 쓰기는 드러내야 한다.

## 실행

[제출한 함수](../../src/rule_replay/compare/state.py)를 실제 비교 모듈로 옮겼다. 실습 파일은 동일한 함수를 가져온다. [검사 13개](test_state_diff.py)는 기본 CI에 포함된다.

```sh
uv sync --frozen
uv run --frozen pytest labs/03_state tests/test_replay.py -q
```

DATABASE_URL이 없으면 설정된 DB에 실행 기록을 저장하는 검사 한 건이 생략된다. 나머지 통합 검사는 임시 SQLite를 사용한다.

## 입력과 출력

`expected`는 독립적으로 작성한 기대 상태다. `observed`는 실행 기록의 조회 목록과 별도 시스템에서 확인한 저장 결과를 합친 자료다. 두 입력은 Snapshot이다. 반환값은 StateDiff 하나다. 차이가 없고 증거가 완전하면 `StateDiff()`가 된다. 최종 회귀 판정은 이후 단계에서 다룬다.

| 비교 대상 | 요구사항 |
|---|---|
| run_id | 이 최상위 필드만 비교에서 제외한다. fields 안의 업무 ID는 다른 필드와 동일하게 비교한다. |
| fields | 기대에만 있는 키는 missing_fields, 관측에만 있는 일반 키는 unexpected_fields, 공통 키 중 값이 다른 키는 changed_fields에 넣는다. 값이나 원문은 반환하지 않는다. |
| forbidden | 관측에 나타난 금지 키는 값이 빈 문자열이어도 forbidden_fields에만 넣는다. 기대 상태 자체가 금지 키를 요구하면 ValueError를 발생시킨다. |
| reads | 독립 조회 이름과 횟수를 비교한다. 순서만 바뀌면 허용한다. 이름이나 횟수가 다르면 reads_differ가 참이다. |
| effects | 외부에 저장된 효과 이름별 횟수를 비교한다. 부족한 횟수만큼 missing_effects에, 초과한 횟수만큼 extra_effects에 이름을 반복한다. 저장 순서는 이 실습에서 비교하지 않는다. |
| 증거 누락 | 관측 effects가 None이면 effects_unknown만 참으로 표시하고 두 효과 튜플은 비워 둔다. 필드와 조회는 계속 비교한다. 빈 튜플은 실제 쓰기 0건이 확인된 상태다. 기대 effects가 None이면 ValueError를 발생시킨다. |

모든 결과 튜플은 문자열 오름차순이다. 문자열은 대소문자를 구분한다. 결과의 빈 항목은 제공된 기본값을 사용한다. 실제 고객 데이터는 입력하지 않는다.

## 입출력 예시

```python
expected = Snapshot("ref", {"status": "accepted"}, ("policy", "order"), ("ticket",))
observed = Snapshot("run-8", {"status": "accepted"}, ("order", "policy"), ("ticket", "ticket"))
compare_state(expected, observed)
# 기대 반환값
StateDiff(extra_effects=("ticket",))
```

## 프로젝트 연결

[실행 분석 화면](../../docs/trace-desktop.png)에서 후보 정책의 잘못된 조항 선택, 접수 누락, 중복 접수, 금지된 자동 환불, 저장 증거 미확인을 재현할 수 있다. [검증 기록](../../docs/verification.md)에 실험 입력과 결과를 남겼다.

다음 과제는 [실습 04 · 의도한 정책 변경과 회귀 구분하기](../04_verdict/)다.
