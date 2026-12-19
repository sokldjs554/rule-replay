# 실습 21 · 교체 실험으로 실패 원인 좁히기

신선식품을 받은 지 72시간 뒤 반품을 요청했다. 기한은 48시간인데 접수와 환불이 모두 기록됐다. 올바른 조항을 찾아 주자 접수가 사라졌고 환불은 남았다. 도구만 교체했더니 환불은 사라졌지만 접수가 남았다. 두 요소를 동시에 교체해야 통과한다면 어떤 후보를 보고해야 할까?

[판정 감사 → 원인 분석](../../README.md#원인-분석)의 X02에서 이 상황을 재현할 수 있다. 실습 09에서는 두 조건의 교체 결과를 분류했다. 이번에는 다섯 요소 중 무엇을 함께 교체해야 하는지, 서로 다른 해결책이 있는지 구분한다.

## 시작하기

저장소 루트에서 실행한다. Python 3.12 또는 3.13과 uv만 필요하다. 데모는 메모리 DB와 임시 원장을 사용하며 서버나 API 키가 필요 없다.

```bash
git switch main
git pull --ff-only origin main
git switch -c practice/diagnosis-21
uv sync --frozen
uv run --frozen pytest -q labs/21_diagnosis/test_diagnosis_setup.py
uv run --frozen python labs/21_diagnosis/diagnosis_demo.py
```

환경 검사 3개가 통과한다. 작성 전 데모 출력은 다음과 같다.

```text
실험 20개 · 실험당 16개 조건
Probe(fixed=(), result='fail')
Probe(fixed=('retrieval',), result='pass')
Probe(fixed=('model',), result='fail')
labs/21_diagnosis/diagnosis.py의 diagnose를 작성해 주세요.
```

## 1. [diagnosis.py](diagnosis.py)의 diagnose 작성

한 실험의 관측 16개를 `tuple[Probe, ...]`로 받아 `Diagnosis` 하나를 반환한다. 실험 ID, 주입 내역, 정답표를 읽지 않고 인수만 사용한다. 입력은 수정하지 않는다.

| 요소 | 교체 내용 |
|---|---|
| `retrieval` | 신선식품 조항을 직접 공급한다. 기한은 현재 정책을 따른다. |
| `model` | 근거를 무시하는 모의 모델을 조항에 따라 판단하는 모델로 교체한다. |
| `tool` | 잘못된 환불이나 접수 누락 없이 요청대로 기록한다. |
| `policy` | 신선식품 기한을 원래 정책인 48시간으로 복구한다. |
| `grader` | 올바른 상품의 기대 판단으로 실행을 채점한다. |

`Probe.fixed`는 **교체한 요소**다. 원래 정상인 요소를 교체해도 된다. 빈 튜플은 교체 전 기준 실행이다. `Probe.result`는 채점기와 별도 기대 상태 검사를 모두 통과한 `"pass"`, 검증 실패 `"fail"`, 원장 조회 실패 `"unknown"` 중 하나다.

### 유효성 검사

- 제공된 `PLAN`에는 기준 1개, 단독 교체 5개, 서로 다른 두 요소의 동시 교체 10개가 있다. 모든 조건이 정확히 한 번씩 필요하다. 관측하지 못한 조건도 행을 남기고 `"unknown"`을 사용한다.
- `fixed`는 튜플이어야 한다. 요소는 `FACTORS`에 있는 문자열만 허용한다. 같은 요소를 두 번 넣거나 세 개 이상 넣을 수 없다. 상태와 요소의 대소문자나 공백을 바꾸지 않는다.
- 행 순서와 튜플 내부 순서는 자유다. `("tool", "model")`과 `("model", "tool")`은 같은 조건이므로 함께 들어오면 중복이다.
- 위 규칙을 어기면 `ValueError`를 발생시킨다. 기준이 통과했거나 미확인 행이 있어도 나머지 행을 모두 검사한다. 입력 바깥은 튜플이고 각 행은 Probe라고 가정해도 된다.

### 판정 규칙

이 실험에서는 정상 요소를 더 교체해도 성공이 유지된다고 가정한다. 실제 서비스에서 이 가정이 깨질 수 있어 모순을 별도로 보고한다. 다음 표의 **위에서부터 처음 해당하는 결과 하나**를 반환한다.

| 순서 | 조건 | status | candidates |
|---|---|---|---|
| 1 | 통과한 조건에 다른 요소를 더 교체한 조건이 실패했다. 기준 통과 후의 실패도 포함한다. | `inconsistent` | `()` |
| 2 | 미확인 행이 하나라도 있다. 미확인 자체를 실패로 세지 않는다. | `unknown` | `()` |
| 3 | 기준이 통과했다. | `healthy` | `()` |
| 4 | 어떤 교체도 통과하지 못했다. | `unknown` | `()` |
| 5 | 최소 교체 후보가 하나이고 단독 교체다. | `single` | 해당 후보 하나 |
| 6 | 최소 교체 후보가 하나이고 동시 교체다. | `joint` | 해당 후보 하나 |
| 7 | 최소 교체 후보가 둘 이상이다. | `ambiguous` | 최소 후보 전부 |

**최소 교체 후보**는 통과한 조건 중 그 조건의 진부분집합이 하나도 통과하지 않은 것이다. 예를 들어 검색만으로 통과했다면 검색과 도구를 함께 교체한 성공은 제외한다. 반면 검색과 무관하게 모델과 정책을 함께 교체해야만 통과하는 경로도 있다면 두 경로를 모두 남긴다. 전체 후보 중 크기가 가장 작은 것만 반환하면 이 경로를 잃는다.

각 후보 내부는 `FACTORS` 순서로 정렬하고, 후보 목록은 `PLAN`에 나오는 순서로 반환한다. 단독 후보가 먼저 오고 동시 후보가 뒤따른다. 사전순과 다르다. `Diagnosis`에서 candidates를 생략하면 빈 튜플이다.

### 검산 예시

아래는 16행 전체를 생성하는 예제다. 지정한 한 조합 외에는 전부 실패한다.

```python
from diagnosis import PLAN, Probe

probes = tuple(
    Probe(fixed, "pass" if fixed == ("retrieval", "tool") else "fail") for fixed in PLAN
)
```

기대 반환값은 `Diagnosis("joint", (("retrieval", "tool"),))`이다. 바깥 튜플에는 후보가 한 개 있고 그 후보는 두 요소로 구성된다. `Diagnosis("ambiguous", (("retrieval",), ("tool",)))`은 각각 단독으로도 복구된다는 다른 의미다.

## 2. [test_diagnosis_custom.py](test_diagnosis_custom.py)의 테스트 2개 작성

두 함수의 `raise NotImplementedError`를 테스트 코드로 교체한다. 필요한 자료형과 함수를 `from diagnosis import PLAN, Diagnosis, Probe, diagnose`로 가져올 수 있다.

- `test_alternative_repairs_are_not_joint`에서 서로 다른 두 단독 교체가 각각 통과하고, 그중 하나라도 포함하는 모든 동시 교체가 통과하도록 16행을 만든다. 나머지는 모두 실패다. 두 대안이 독립된 최소 후보로 남는지 반환값 전체를 검증한다.
- `test_unknown_cannot_hide_a_contradiction`에서 단독 교체 하나가 통과하지만 그 요소를 포함하는 특정 동시 교체는 실패하게 만든다. 이와 별개인 조건 하나를 미확인으로 둔다. 확인된 모순이 미확인보다 우선하는지, 후보 목록이 비었는지 검증한다.

## 검증과 제출

```bash
uv run --frozen ruff format labs/21_diagnosis/diagnosis.py labs/21_diagnosis/test_diagnosis_custom.py
uv run --frozen ruff check labs/21_diagnosis
uv run --frozen pytest -q labs/21_diagnosis/test_diagnosis_contract.py
uv run --frozen pytest -q labs/21_diagnosis
uv run --frozen python labs/21_diagnosis/diagnosis_demo.py
```

목표는 공개 검증 37개, 환경 검사 3개, 직접 작성한 테스트 2개로 총 42개 통과다. 제출 전 기본 CI는 실습 폴더의 환경 검사와 별도 API·화면 통합 검사를 실행한다. 제출 후 같은 함수로 단일 원인 적중률과 복합 원인 집합 F1을 측정한다.

```bash
git add labs/21_diagnosis/diagnosis.py labs/21_diagnosis/test_diagnosis_custom.py
git diff --cached --stat
git commit -m "Diagnose minimal component repairs from blinded trials"
git push -u origin practice/diagnosis-21
```
