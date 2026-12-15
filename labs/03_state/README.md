# 실습 03 · 실행 기록과 외부 시스템 상태 비교

에이전트가 반품을 접수했다고 답해도 실제 접수 기록이 없거나 두 번 저장됐을 수 있다. 이 실습에서는 이미 수집된 합성 증거를 비교한다. 실행할 때마다 바뀌는 ID와 독립 조회 순서는 무시하고, 누락된 증거와 중복 쓰기는 드러내야 한다.

## 시작

저장소 루트에서 브랜치를 처음 만들 때 실행한다. Python 3.12와 uv만 필요하다.

```sh
git switch main
git pull --ff-only origin main
git switch -c practice/state-03
uv sync --frozen
uv run --frozen pytest labs/03_state -q
```

처음에는 제공된 검사 11개가 모두 NotImplementedError로 실패한다. 제출 전까지 기본 CI의 pytest 대상에서 분리했다. DB, 외부 API, 키는 사용하지 않는다.

## 직접 작성할 부분

- [state_diff.py](state_diff.py)의 `compare_state(expected, observed, forbidden)` 본문을 작성한다. 제공된 자료형과 서명을 유지하고 입력은 변경하지 않는다.
- [test_state_diff.py](test_state_diff.py)에 기존 검사가 놓칠 수 있는 테스트 2개를 추가한다. 각 테스트가 잡는 오류를 한 줄씩 설명한다.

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

## 검증과 제출

```sh
uv run --frozen ruff format labs/03_state
uv run --frozen ruff check labs/03_state
uv run --frozen pytest labs/03_state -q
git add labs/03_state/state_diff.py labs/03_state/test_state_diff.py
git commit -m "Compare observed external state with expected effects"
git push -u origin practice/state-03
```
