# 실습 76 · 같은 심사 시각에 종결 근거 대조하기

주문 A의 종결 근거는 시각 4~8에, B의 근거는 8~12에 유효했다. 시각 8에 심사하면 두 사건 모두 종결을 입증할 수 있다. 9에 심사하면 B만 입증할 수 있다. 두 사건을 함께 입증할 수 있었던 공통 구간은 여전히 **[8, 8]**이다.

실습 75에서 검증한 사건별 조회를 사용해 이번에는 **사건별 유효 구간**, **전체 명단의 공통 구간**, **지정한 시각의 판정**을 구별한다. 시각은 한 실행기에서 발생 순서대로 부여한 양의 정수다. 1은 첫 번째 순번이며 초나 밀리초를 뜻하지 않는다.

## 1. 실행 환경

저장소 루트에서 실행한다. 기본 환경은 SQLite를 사용한다. Docker와 API 키가 필요 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/76_cutoff/test_cutoff_setup.py
uv run --frozen python labs/76_cutoff/cutoff_demo.py
```

[제출 구현](../../src/rule_replay/experiments/handoff_cutoff.py)을 패키지로 옮겨 [실습](cutoff.py)과 읽기 전용 API에서 함께 사용한다. 기본 CI는 환경 검사 12개, [계약 테스트](test_cutoff_contract.py) 72개와 [직접 작성한 테스트](test_cutoff_custom.py) 2개를 실행한다. [공개 데모](https://rule-replay-showcase.ykh13571.chatgpt.site/#handoff-cutoff)에서 사건별 구간과 심사 시각을 대조할 수 있다.

## 2. 입력과 출력

[입출력 타입과 검증 함수](../../src/rule_replay/experiments/handoff_cutoff_inputs.py)는 준비돼 있다. 같은 사건에서 이관표와 원장을 두 차례씩 읽는다. 한 차례 안에서 어느 저장소를 먼저 읽어도 된다.

| 타입 | 의미 |
| --- | --- |
| Guard | 실습 74의 기준 이관표, 보고 순번, 주문, 접수 키, 원장 버전 |
| Scan(head_at, head, order_at, proof) | 이관표 조회 시각과 응답, 주문 원장 조회 시각과 응답 |
| Pair(incident, first, last) | 사건 ID와 두 차례의 Scan. 각 차례는 누락되면 None |
| Span(finding, start, end) | 한 사건의 판정과 유효한 첫 정수 시각, 마지막 정수 시각 |
| Coverage(findings, start, end) | 심사 기준 명단 순서의 판정 튜플과 전체 공통 구간 |

두 반환형에서 구간이 없으면 start, end는 모두 None이다. 경계가 같은 구간은 그 시각 하나를 포함한다. Finding은 실습 72의 `Finding(status, reason)`이다.

작은 입력을 만드는 예시다. 아래 두 차례의 조회 시각은 각각 1과 3, 9와 11이다.

```python
from rule_replay.experiments.handoff_cutoff_inputs import Pair, Scan
from rule_replay.experiments.handoff_finalize_inputs import Guard
from rule_replay.experiments.handoff_inputs import Notice, ticket_for
from rule_replay.experiments.handoff_snapshot_inputs import Head
from rule_replay.experiments.handoff_trial import example
from rule_replay.experiments.reconcile_trial import snapshot
from rule_replay.experiments.triage_inputs import Proof

event = example()
item = event.intent
ticket = ticket_for(event)
g = Guard(ticket, 3, item.binding, item.key, item.revision + 1)
h = Head(1, Notice(ticket, "recorded"), 3, 3)
p = Proof(item.binding, "primary", snapshot(item, "commit"))
a = Scan(1, h, 3, p)
b = Scan(11, h, 9, p)
row = Pair(ticket.incident, a, b)
```

## 3. certify_span(guard, first, last) → Span

아래 순서대로 판단한다.

1. [validate_guard](../../src/rule_replay/experiments/handoff_finalize_inputs.py)와 validate_scan으로 입력 전체를 검사한다. 형식 오류는 ValueError다. 한쪽이 None이어도 다른 쪽은 검사한다. 같은 Scan의 두 조회 시각은 달라야 한다. bool은 정수 시각으로 인정하지 않는다.
2. 한 차례라도 None이면 `unknown / missing`이다. 유효한 Proof의 state가 None이면 실습 75의 원장 판정에 맡긴다.
3. **첫 차례의 두 조회가 모두 끝난 뒤이며 두 번째 차례의 어느 조회도 시작하기 전**인 정수 시각만 후보로 삼는다. 조회 자체의 시각은 제외한다. 후보가 하나도 없으면 `unknown / no_gap`이다. 순서를 바꾸거나 보간하지 않는다.
4. [실습 75의 judge_window](../../src/rule_replay/experiments/handoff_snapshot.py)로 두 원장 응답을 각각 검사한다. 두 검사 모두 같은 guard, 첫 이관표와 마지막 이관표를 쓴다. 원장 응답만 첫 번째와 두 번째로 달라진다. 이관표 변경 번호가 늘었을 때 재조회하지 않는다.
5. 두 판정 중 우선순위는 disputed → unknown → pending → resolved 순이다. 같은 상태이면 첫 번째 사유를 사용한다. 두 판정 모두 `resolved / closed`일 때만 구간을 반환한다. 이외에는 판정만 보존한다.

| 입력 | 기대 결과 |
| --- | --- |
| g, a, b | Span(Finding("resolved", "closed"), 4, 8) |
| 첫 원장 조회를 7로 변경 | Span(Finding("resolved", "closed"), 8, 8) |
| 첫 원장 조회를 8로 변경 | Span(Finding("unknown", "no_gap")) |
| 마지막 이관표의 stamp만 3으로 증가 | Span(Finding("unknown", "unstable")) |
| 두 번째 원장의 버전만 증가 | Span(Finding("disputed", "ledger_changed")) |

## 4. audit_cutoff(guards, rows, cutoff) → Coverage

- guards는 비어 있지 않은 Guard 튜플이고 rows는 빈 값도 허용하는 Pair 튜플이다. cutoff는 양의 정수다. 입력 전체의 형식, validate_guard, validate_pair, validate_tick을 먼저 확인한다.
- 기준 명단에서 사건 ID 중복 또는 주문 binding 중복, rows에서 Pair.incident 중복 또는 명단 밖의 사건은 ValueError다. 중복이 동일한 내용이어도 거부한다.
- Pair.incident로 입력을 연결한다. 응답 내부의 다른 사건 ID는 판정 대상이다. 반환 순서는 항상 guards 순서다. 명단에 있는 사건의 행이 아예 없으면 `unknown / missing`으로 유지한다.
- 각 사건의 certify_span 결과에서 구간이 없으면 사유를 그대로 유지한다. 유효 구간이 있으나 cutoff가 그 구간 밖이면 그 사건만 `unknown / outside`로 바꾼다. 양 끝은 포함한다.
- 공통 구간은 **지정한 cutoff와 무관하게** 모든 사건의 원래 유효 구간이 겹치는 범위다. 단 한 건이라도 구간이 없거나 공통 정수 시각이 없으면 두 경계는 None이다. 공통 구간이 없어도 개별 판정을 유지한다.

예시 입력에서 `audit_cutoff((g,), (row,), 9)`의 결과는 `Coverage((Finding("unknown", "outside"),), 4, 8)`이다.

## 5. 직접 작성할 회귀 테스트

작은 입력을 직접 만들고 판정의 상태와 사유, 순서, 구간 양 끝을 모두 검사한다. 두 번째 사건은 별도의 사건 ID와 주문 binding을 사용하고 응답에도 같은 값을 반영한다. 유효한 식별자는 소문자 16진수 64자리다. 실행기 결과를 정답으로 가져오지 않는다.

1. `test_common_interval_is_one_tick` — A [4, 8], B [8, 12]로 구성한다. 심사 시각 8에는 둘 다 closed, 9에는 A만 outside다. 두 결과 모두 공통 구간은 [8, 8]이다.
2. `test_disjoint_even_when_each_case_is_closed` — A [4, 8], B [10, 12]로 구성한다. 각각의 Span은 closed다. 명단은 A, B로 두고 행은 B, A 순서로 전달한다. 시각 10에서 판정은 outside, closed 순서이며 공통 구간은 없다.

## 6. 작성 후 검증

```bash
uv run --frozen pytest -q labs/76_cutoff
uv run --frozen python labs/76_cutoff/cutoff_demo.py --check
uv run --frozen ruff check labs/76_cutoff
uv run --frozen ruff format --check labs/76_cutoff
```

통합 시점에 86개가 통과했다. Docker가 있으면 미리보기나 `--check`에 `--layout postgres`, `--layout sqlite-pg`, `--layout pg-sqlite` 중 하나를 추가할 수 있다. 순서는 이관표, 주문 원장이다.

[실행기](../../src/rule_replay/experiments/handoff_cutoff_trial.py)는 실습 75의 종결 유지 대조에서 같은 11건을 사용한다. 전체 공통 구간은 두 모델의 11건을 함께 계산한다. 합성 배포 심사는 기존처럼 모델별로 적용한다. 종결을 주장한 사건의 근거가 부족하면 해당 모델을 차단한다. 다른 66건은 대기하므로 종결 11건이 모두 유효해도 배포는 보류된다.

| 대조 | 심사 시각 | 공통 구간 | 근거 부족 건수 0.5B / 1.5B |
| --- | --- | --- | --- |
| stable · 두 조회 사이 심사 | 23 | [23, 23] | 0 / 0 |
| expired · 같은 기록으로 늦게 심사 | 46 | [23, 23] | 1 / 10 |
| split · 두 집단의 관측 시기 분리 | 6 | 없음 | 1 / 10 |
| late · 마지막 주문만 심사 뒤 조회 시작 | 21 | [24, 24] | 0 / 1 |
| aba · 종결 표시 취소 후 복구 | 24 | 없음 | 1 / 0 |
| revised · 원장 버전 변경 | 23 | 없음 | 0 / 1 |
| missing · 한 사건 재조회 누락 | 23 | 없음 | 1 / 0 |

공통 순서가 있는 실험 환경에서 두 저장소가 최신 커밋을 반환하고, 모든 변경이 해당 변경 번호나 원장 버전을 증가시키며 값이 재사용되지 않는다고 가정한다. 서로 동기화되지 않은 두 서버의 시계만으로 같은 결론을 낼 수 없다. 심사 이후 상태나 실제 배포까지의 원자성을 보장하지 않는다.
