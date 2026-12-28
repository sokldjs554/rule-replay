# 실습 80 · 세 요소를 함께 바꿔야 복구되는가

실습 21의 최초 진단은 그대로 둔다. 이번에는 단독·두 요소 교체로 설명되지 않은 실험에 세 요소 교체 관측을 추가한다. 통과한 조합이 유일한지, 대안이 있는지, 근거가 부족한지 구분한다.

## 제출 및 통합 결과

- [서비스 구현](../../src/rule_replay/audit/triplet.py)의 `judge(probes: tuple[Probe, ...]) -> Diagnosis`를 실습과 API에서 함께 사용한다.
- `test_triplet_custom.py`에서 순서를 섞은 입력과 통과 두 건에 미확인 한 건이 섞인 입력을 검증한다.

입력은 `rule_replay.audit.diagnosis`의 `Probe(fixed, result)`뿐이다. `PLAN`과 `FACTORS`, 같은 모듈의 `Diagnosis`를 쓸 수 있다. 세 요소 조건의 표준 순서는 `itertools.combinations(FACTORS, 3)`과 같다. 사례 ID, 주입 목록, 정답표, 파일이나 DB를 읽지 않는다.

## 판정 순서

1. 교체 전 1개, 단독 5개, 두 요소 10개, 세 요소 10개를 각각 한 번씩 받아야 한다. 입력 행과 요소 순서는 자유다. `fixed`는 등록 요소가 중복 없이 들어 있는 튜플이다. 방향만 바꾼 중복, 누락, 계획 밖 조합, 잘못된 결과는 `ValueError`다. 결과는 `pass`, `fail`, `unknown`만 허용한다.
2. 앞의 세 종류 중 한 조건이라도 통과하면 이 추가 검증 대상에서 제외한다. 다른 조건에 미확인이 있어도 `ValueError`를 먼저 낸다.
3. 하나라도 미확인이 있거나 세 요소 통과가 전혀 없으면 `Diagnosis("unknown")`을 반환한다.
4. 세 요소 통과가 하나면 `joint`, 여러 개면 `ambiguous`다. 통과 조합 전부를 표준 조합 순서로 반환한다. 각 조합 내부도 `FACTORS` 순서를 따른다.

예를 들어 26개 중 `Probe(("grader", "policy", "model"), "pass")`만 통과하고 나머지가 모두 실패했다면 출력은 `Diagnosis("joint", (("model", "policy", "grader"),))`이다. 이때 다른 한 건을 미확인으로 바꾸면 `Diagnosis("unknown")`이다.

## 저장소 루트에서 실행

```bash
uv sync --frozen
uv run --frozen python labs/80_triplet/triplet_demo.py
uv run --frozen pytest -q labs/80_triplet/test_triplet_setup.py
```

첫 명령으로 환경을 맞춘 뒤 합성 재현 26건과 입력 검사를 확인한다. 별도 서버, 토큰, 유료 API가 필요 없다.

```bash
uv run --frozen pytest -q labs/80_triplet
uv run --frozen python labs/80_triplet/triplet_demo.py --judge
uv run --frozen ruff check labs/80_triplet
uv run --frozen ruff format --check labs/80_triplet
```

기본 CI에 준비 검사 1개, 계약 검사 16개, 직접 작성한 검사 2개를 포함한다. X20에서 `--judge`를 실행하면 아래 결과가 나온다.

```text
Diagnosis(status='joint', candidates=(('retrieval', 'model', 'tool'),))
```

**판정 감사 → 원인 분석 → 미확인 → X20 → 세 요소 교체**에서도 같은 결과를 확인한다. 추가 검증은 최초 점수와 배포 근거에서 제외한다.
