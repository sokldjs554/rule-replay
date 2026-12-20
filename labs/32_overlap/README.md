# 실습 32 · 평가 분할 사이의 유사한 실행 찾기

개발 때 본 발권 알림 이력에서 알림 하나만 빼고 잠금 평가에 넣으면 어떻게 될까? [실습 10](../10_split/)은 같은 가족이거나 정규화한 입력이 같은 그룹을 찾는다. 이번에는 사건 순서를 비교해서 **사람이 추가 검토할 쌍**을 찾는다. 유사도만으로 중복이나 독립성을 확정하지 않는다.

## 시작

저장소 루트에서 실행한다. 공개 예시만으로 실습을 끝낼 수 있다.

```bash
git switch main
git pull --ff-only origin main
git switch -c practice/overlap-32
uv sync --frozen
uv run --frozen pytest -q labs/32_overlap/test_overlap_setup.py
uv run --frozen python labs/32_overlap/overlap_demo.py
```

환경 검사 3개가 통과하고 공개 이력 6건과 정확 일치 그룹 2개가 출력된다. [버전 관리 → 실행 이력 중복 검사](../../docs/overlap-desktop.png)에서 **토큰 원문**을 켜면 같은 입력을 볼 수 있다.

[trace_overlap.py](trace_overlap.py)와 [test_overlap_custom.py](test_overlap_custom.py)만 수정한다. 타입과 함수 이름은 유지한다.

## 1. lcs_length(left, right)

두 입력은 각각 사건 토큰을 순서대로 담은 문자열 튜플이다. 양쪽에서 순서를 유지하면서 고를 수 있는 가장 긴 공통 부분 수열의 **길이**를 정수로 반환한다.

- 중간 토큰은 건너뛸 수 있다. 순서를 바꾸거나 한 위치를 두 번 쓸 수 없다.
- 토큰 하나가 비교 단위다. 대소문자, 숫자, 공백을 바꾸지 않고 문자열 전체를 비교한다.
- 한쪽이 비어 있으면 0이다. 이 함수에는 유효한 토큰만 들어온다.
- 반복 토큰이 많거나 한쪽 길이가 1,200인 입력도 처리한다. 동적 계획법을 권장한다.

```python
left = ("동의", "조회", "조회", "철회")
right = ("동의", "조회", "철회")
assert lcs_length(left, right) == 3
```

## 2. review_pairs(rows, threshold=90)

[Trace](../../src/rule_replay/holdout/traces.py)의 튜플을 받아 조건을 만족하는 모든 쌍을 `tuple[Pair, ...]`로 반환한다. 각 행의 필드는 `id`, `domain`, `split`, `family`, `tokens`다. 공개 실습의 보정·잠금 표시는 분할을 흉내 낸 예시다.

1. 모든 행을 검사한다. ID가 전체에서 중복되거나 토큰 튜플이 비었거나 빈 문자열 또는 공백뿐인 토큰이 있으면 `ValueError`다. ID와 업무·분할의 기본 형식은 이미 검증됐다.
2. threshold는 1부터 100까지의 정수다. 불리언, 실수, 문자열 등은 허용하지 않는다. 빈 입력이거나 비교할 쌍이 없어도 잘못된 값은 `ValueError`다.
3. domain이 같고 split이 다른 두 행만 비교한다. dev, calibration, locked 중 어느 조합이든 가능하다. family는 이 함수의 필터가 아니다. 실습 10의 그룹 판정은 별도로 수행한다.
4. common은 1번 함수로 계산한 길이, total은 두 입력 길이의 합이다. 유사도는 `200 × common / total` 퍼센트다. 반올림하지 않고 threshold **이상**인 쌍만 포함한다. 완전히 같은 이력도 포함한다.
5. 한 쌍을 한 번만 담는다. ID를 파이썬 문자열 오름차순으로 비교해 작은 쪽을 left, 큰 쪽을 right에 넣는다. 결과도 `(left, right)` 오름차순이다. 해당 쌍이 없으면 `()`를 반환한다. 입력은 변경하지 않는다.

```python
a = Trace(id="A", domain="consent", split="dev", family="F1", tokens=("동의", "조회", "철회"))
b = Trace(id="B", domain="consent", split="locked", family="F2", tokens=("동의", "철회"))
assert review_pairs((b, a), 80) == (Pair("A", "B", 2, 5),)
assert review_pairs((b, a), 81) == ()
```

## 3. 직접 작성할 테스트

[test_overlap_custom.py](test_overlap_custom.py)에 필요한 import를 추가한다. [제공 테스트](test_overlap_contract.py)와 다른 입력으로 두 본문을 작성한다.

1. 같은 토큰을 같은 횟수만큼 포함하되 반복 토큰의 위치를 바꾼다. 순서 때문에 공통 길이가 전체 길이보다 작아지는 예를 만들고 양방향의 기대 길이를 명시한다.
2. 한 업무에서 개발 이력 하나와 같은 보정 분할의 두 이력을 사용해 정확히 경계에 있는 두 쌍을 만든다. 다른 업무에 같은 토큰의 이력도 넣는다. 기대하는 Pair 두 개와 기준을 1 높였을 때의 빈 결과를 검사한다.

## 검증과 제출

```bash
uv run --frozen ruff format labs/32_overlap
uv run --frozen ruff check labs/32_overlap
uv run --frozen pytest -q labs/32_overlap
uv run --frozen python labs/32_overlap/overlap_demo.py --score
uv run --frozen python labs/32_overlap/overlap_demo.py --score --threshold 95
```

작성 전에는 3개 통과, 미구현으로 47개 실패한다. 완료 목표는 환경 3개, 계약 45개, 직접 작성한 2개까지 총 50개 통과다. 제출 전 기본 CI에는 환경 검사만 넣었다. 공개 예시의 기대 결과는 90%에서 6쌍, 95%에서 2쌍이다. 이 두 기준은 경계 동작을 연습하기 위한 값이다.

```bash
git add labs/32_overlap/trace_overlap.py labs/32_overlap/test_overlap_custom.py
git diff --cached --stat
git commit -m "Find similar replay sequences across dataset splits"
git push -u origin practice/overlap-32
```

비공개 자료는 제출하지 않는다. [후보 생성과 재현 절차](../../docs/holdout.md#항공과-동의-실행-후보)는 별도로 관리한다.
