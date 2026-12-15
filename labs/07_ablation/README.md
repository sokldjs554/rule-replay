# 실습 07 · 한 요인씩 바꿔 모델 비교하기

같은 고객 요청을 두 설정으로 실행한 기록을 비교한다. 한 시나리오에서 파생된 여러 사례와 반복 실행은 묶어서 다룬다. 이번 실습에서는 저장된 값만 사용한다. 표본의 비용과 지연 시간은 계산 연습용 가상 값이다.

## 시작

저장소 루트에서 아래 명령을 실행한다. DB나 API 키가 필요 없다.

```sh
git switch main
git pull --ff-only origin main
git switch -c practice/ablation-07
uv sync --frozen
uv run --frozen pytest labs/07_ablation -q
```

처음에는 19개 검사가 모두 NotImplementedError로 실패한다. 제출 전에는 기본 CI의 pytest 대상에서 제외한다.

## 직접 작성할 부분

1. [ablation.py](ablation.py)의 `compare(baseline, candidate, *, draws=2000, seed=42)`를 구현한다. 보조 함수는 자유롭게 추가해도 된다. 표준 라이브러리만 사용하고 입력이나 전역 난수 상태를 바꾸지 않는다.
2. [test_ablation.py](test_ablation.py)의 공개 검사를 유지하고 새 테스트 함수 두 개를 작성한다. 첫 번째는 사례 수가 다른 가족들을 함께 비교할 때, 두 번째는 공개 검사에 없는 잘못된 입력을 받을 때의 동작을 검증한다. 각각 어떤 오류를 잡는지 주석으로 설명한다.

## 입력 검증

`Arm` 하나는 비교할 설정 하나와 그 설정에서 얻은 실행 기록을 담는다. 아래 조건을 위반하면 `ValueError`를 발생시킨다. 매개변수와 필드 타입은 정의된 타입을 따른다고 가정한다.

- 양쪽 모두 같은 모드여야 한다. `replay`는 고정 기록, `live`는 이미 수집한 실모델 결과다. 어떤 모드에서도 네트워크를 호출하지 않는다.
- `policy`, `prompt`, `retrieval`, `model` 중 정확히 한 필드만 달라야 한다. 바뀐 필드 이름이 `factor`다.
- 양쪽에 각각 한 건 이상 기록이 필요하다. `(family, case_id, repeat)`가 한 쌍의 키다. 각 설정 내 중복이 없어야 하고 양쪽의 전체 키 집합이 같아야 한다. 행 순서는 달라도 된다.
- 반복 번호, 비용, 지연 시간은 0 이상이어야 한다. `draws`는 1 이상이어야 한다.

## 출력

| 필드 | 요구사항 |
|---|---|
| pairs, families | 매칭된 키 수와 고유 시나리오 가족 수 |
| baseline, candidate | 각각의 Metrics. 성공 건수와 전체 실행 대비 성공 비율(0~1)을 계산한다. |
| total_microusd | 실패 비용을 포함한 합계. 각 행에는 재시도 비용이 이미 포함돼 있다. 1달러는 1,000,000 마이크로달러다. |
| per_success_microusd | 총비용을 성공 건수로 나눈 값. 성공 0건이면 None |
| p95_ms | 전체 지연 시간을 오름차순으로 정렬했을 때 1부터 세어 ceil(0.95 × 건수)번째 값 |
| delta | 후보 성공 비율에서 기준 성공 비율을 뺀 값. 비율은 반올림하지 않는다. |
| ci95 | 시나리오 가족 단위로 짝지어 복원 추출한 성공 비율 차이의 95% 구간 |

### 구간을 재현하는 규칙

가족 ID를 오름차순 정렬한다. 함수 호출당 `random.Random(seed)` 인스턴스 하나를 사용한다. 각 회차에 `choices`로 가족 수만큼 복원 추출한다. **양쪽에 같은 추출 결과를 적용**한다. 같은 가족이 두 번 뽑히면 그 가족에 속한 모든 사례와 반복을 양쪽에 두 번씩 포함한다.

회차별 차이는 뽑힌 전체 행을 기준으로 계산한다. 가족별 비율을 단순 평균하면 가족 크기가 다를 때 결과가 달라진다. `draws`회 결과를 오름차순 정렬한 뒤 2.5%, 97.5% 각각에 p95와 같은 순위 규칙을 적용한다. 테스트의 10회 추출은 구현 재현을 위한 작은 예시다. 가족 한 개로 얻은 구간에서 일반화 성능을 추론하지 않는다.

## 입출력 예시

```python
from dataclasses import replace
from ablation import Arm, Run, compare

first = Run("returns", "R10", 0, False, 120, 40)
before = Arm("replay", "v8", "p12", "basic", "m1", (first,))
after = replace(before, model="m2", runs=(replace(first, success=True),))
result = compare(before, after)
# factor="model", pairs=1, families=1, delta=1.0, ci95=(1.0, 1.0)
# baseline.per_success_microusd=None, candidate.per_success_microusd=120.0
```

## 검증과 제출

```sh
uv run --frozen ruff format labs/07_ablation
uv run --frozen ruff check labs/07_ablation
uv run --frozen pytest labs/07_ablation -q
git add labs/07_ablation/ablation.py labs/07_ablation/test_ablation.py
git diff --cached --stat
git commit -m "Compare paired runs by scenario family and cost per success"
git push -u origin practice/ablation-07
```
