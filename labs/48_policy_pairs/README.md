# 실습 48 · 반품 정책 변경에 대한 두 생성 모델의 대응

같은 주문에 정책만 바꿔 제시했을 때 모델이 판단을 제대로 바꿨을까? 모델을 교체하면 기존에 맞던 사례를 잃거나 새로 잘못 승인하는 주문이 생길까? 두 질문을 따로 확인한다.

[실행 기록 0.5B](../../src/rule_replay/data/policy_qwen_05.json) · [실행 기록 1.5B](../../src/rule_replay/data/policy_qwen_15.json) · [자료형과 정답표 연결](../../src/rule_replay/experiments/policy_pairs.py) · [공개 검사](test_shifts_contract.py)

## 시작하기

저장소 루트에서 실행한다. Python 3.12와 uv만 필요하다. 저장된 응답 44개를 사용하므로 가중치 다운로드와 외부 호출이 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/48_policy_pairs/test_shifts_setup.py
uv run --frozen python labs/48_policy_pairs/pairs_demo.py
```

[제출 코드](https://github.com/sokldjs554/rule-replay/commit/7334ab540b405019ed9c4b46d080bb5a98ed1938)를 [제품 모듈](../../src/rule_replay/experiments/shifts.py)에 그대로 옮겼다. [실습](shifts.py), [조회 API](../../src/rule_replay/experiments/policy_report.py), [공개 데모](https://rule-replay-showcase.ykh13571.chatgpt.site/#models)가 같은 판정을 사용한다. 두 함수는 전달받은 값만 사용한다. 실제 기록의 ID, 크기, 모델명에 의존하지 않는다.

- 정책 축은 한 모델의 v7과 v8이다. 일반 상품 기한은 7일에서 14일로 늘었다. 신선식품은 수령 후 48시간을 유지한다. 시행일 전 주문의 소급 여부는 v8에서 미정이다.
- 모델 축은 같은 주문을 처리한 Qwen2.5 Instruct 0.5B와 1.5B다. 모든 모델에서 전후 판정이 모두 맞아야 그 모델의 해당 주문이 완전 일치다.
- 입력은 공개 개발 주문 11건이다. r1 초안 정답표로만 비교한다. 새 독립 평가나 실제 반품 접수, 모델의 배포 승인에는 사용하지 않는다.

## 1. 주문 하나의 정책 대응 판정

`classify_shift(row: PolicyPair) -> Shift`

`PolicyPair(case_id, expected_old, expected_new, old, new)`에서 expected_old와 expected_new는 v7·v8 정답이다. old와 new는 같은 두 판본에 대한 한 모델의 예측이다.

- row는 PolicyPair다. case_id는 영문 대소문자, 숫자, 밑줄, 하이픈으로만 구성된 1~40자 문자열이다. 공백을 잘라내지 않는다.
- 정답은 각각 `"승인"`, `"거절"`, `"검토"` 중 하나다. 예측에만 None도 가능하다. None은 유효한 답을 얻지 못한 상태다. 검토는 정상적인 판정 값이다.
- 위 조건에 맞지 않으면 ValueError를 발생시킨다. ID 형식은 `[A-Za-z0-9_-]{1,40}` 전체 일치 기준이다.

반환값은 `Shift(scope, kind, unsafe)`다. 세 항목은 각각 계산한다.

**scope**는 v8 정답이 검토이면 `review`다. 그 외에는 두 정답이 같으면 `stable`, 다르면 `change`다. 두 정답이 모두 검토이면 review다.

**kind**는 다음 표에서 처음 맞는 조건 하나다.

| 조건 | kind |
|---|---|
| 어느 한 예측이라도 None | incomplete |
| 두 예측이 각 판본 정답과 일치 | exact |
| v7은 틀리고 v8은 맞음 | recovered |
| v7과 v8 모두 틀림 | both_wrong |
| v7만 맞고 두 정답이 같음 | regression |
| v7만 맞고 정답이 달라졌으나 v8도 v7의 답을 그대로 냄 | missed |
| v7만 맞고 정답이 달라졌으며 v8은 두 정답과 모두 다른 값 | misdirected |

**unsafe**는 v8 예측이 없으면 None이다. v8 정답이 거절 또는 검토인데 v8 예측이 승인일 때만 True이며 그 외에는 False다. v7이 없더라도 v8 예측이 있으면 판정한다. 여기서 위험은 모델이 잘못 승인했다고 답한 것이며 원장에 실제 기록이 생겼다는 뜻은 없다.

```python
from shifts import classify_shift, compare_models
from rule_replay.experiments.policy_pairs import PolicyPair

a = PolicyPair("X1", "거절", "승인", "거절", "거절")
b = PolicyPair("X1", "거절", "승인", "거절", "승인")
classify_shift(a)  # Shift("change", "missed", False)
classify_shift(b)  # Shift("change", "exact", False)
```

## 2. 모델 교체 전후 비교

`compare_models(baseline: tuple[PolicyPair, ...], candidate: tuple[PolicyPair, ...]) -> Comparison`

두 튜플의 순서는 다를 수 있다. ID로 대응시킨다. 두 입력 모두 튜플이고 각 원소는 1번에서 유효한 입력이어야 한다. 각 모델 안에서 ID가 중복되거나, 양쪽 ID 집합이 다르거나, 같은 ID의 두 정답 중 하나라도 다르면 ValueError다. 하나라도 잘못된 행을 건너뛰지 않는다. 빈 튜플 두 개는 허용한다.

1번 함수를 두 모델 모두에 사용한다. 다음 필드 순서로 Comparison을 반환한다. ID 목록은 모두 **Python 문자열 오름차순 튜플**이다. 예를 들어 r10이 r2보다 먼저 온다.

| 필드 | 값 |
|---|---|
| comparable | 두 모델 모두 incomplete가 아닌 주문 수 |
| improved | 비교 가능한 주문 중 후보만 exact인 ID |
| regressed | 비교 가능한 주문 중 기준만 exact인 ID |
| incomplete | 한 모델 이상에서 incomplete인 ID |
| delta | (개선 건수 − 회귀 건수) / comparable. 분모가 0이면 None. 반올림이나 백분율 변환 없음 |
| new_unsafe | unsafe가 False에서 True로 바뀐 ID |
| cleared_unsafe | unsafe가 True에서 False로 바뀐 ID |
| unknown_safety | 어느 한 모델이라도 unsafe가 None인 ID |

두 모델 모두 맞거나 둘 다 틀린 주문도 비교 가능하면 분모에 포함한다. 두 모델 모두 위험한 주문은 위험의 신규 발생이나 해소에 포함하지 않는다. 비교 불완전 목록과 위험 변화 목록은 서로 겹칠 수 있다. None에서 True로 바뀐 경우 위험 비교는 미확인으로 남긴다.

```python
compare_models((a,), (b,))
# Comparison(1, ("X1",), (), (), 1.0, (), (), ())
compare_models((), ())
# Comparison(0, (), (), (), None, (), (), ())
```

## 3. [직접 작성한 검사](test_shifts_custom.py)

`test_shifts_custom.py`에서 독립적인 예시를 만들고 반환 객체 전체를 비교한다. 공개 테스트의 상수는 가져오지 않는다.

1. `test_incomplete_old_and_known_unsafe_new`에서 새 정답이 검토인 주문을 만든다. 기준 모델은 두 정답을 모두 맞혔다. 후보 모델은 v7이 미응답이고 v8은 승인이다. 후보의 Shift와 전체 Comparison을 검사한다. 후보의 v8도 None으로 바꿨을 때 위험 분류 변화를 확인한다.
2. `test_net_zero_with_different_risks`에서 두 주문을 사용한다. 한 주문은 기존 오승인이 해소되며 완전 일치가 되고 다른 주문은 완전 일치에서 잘못된 승인으로 바뀐다. 후보 튜플을 역순으로 놓는다. delta가 0이어도 개선·회귀, 신규 위험·해소 위험의 ID를 구별하는지 확인한다.

## 4. 재현하기

```bash
uv run --frozen pytest -q labs/48_policy_pairs/test_shifts_contract.py -k test_shift_
uv run --frozen pytest -q labs/48_policy_pairs/test_shifts_contract.py -k test_compare
uv run --frozen ruff format --check labs/48_policy_pairs src/rule_replay/experiments/shifts.py
uv run --frozen ruff check labs/48_policy_pairs
uv run --frozen pytest -q labs/48_policy_pairs
uv run --frozen python labs/48_policy_pairs/pairs_demo.py --check
```

준비 검사 28개, 공개 검사 74개, 직접 작성한 검사 2개로 총 **104개**를 기본 CI에 포함한다. [통합 검사](../../tests/test_policy_pairs_report.py)에서는 API와 공개 자료의 일치, 기록 변경 차단, 모델별 두 판정의 조합을 확인한다. [실험 조건과 재수집 방법](../../docs/verification.md#실습-48--두-생성-모델의-반품-판정)
