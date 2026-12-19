# 실습 22 · 검색을 보류할 때의 정확도와 처리 범위

조항 검색 모델이 일반 상품과 신선식품 중 하나를 고른다. 두 점수가 비슷할 때 사람에게 검토를 넘기면 남은 판정의 정확도는 높아질 수 있다. 그 과정에서 원래 맞혔던 요청은 얼마나 빠질까?

[모델 비교 → 검색 보류 기준 실험](../../README.md#검색-보류-기준-실험)에서 E의 R05와 R14를 살펴보자. R05는 오답인데 점수 차이가 0.021276이다. 정답인 R14의 차이는 0.011372로 더 작다. 점수 차이를 정답 확률로 해석할 수 없는 이유다.

## 시작하기

저장소 루트에서 실행한다. 점수는 CPU에서 실제 측정해 저장했다. 실습에는 모델 설치, 별도 서버, API 키가 필요 없다.

```bash
git switch main
git pull --ff-only origin main
git switch -c practice/selective-22
uv sync --frozen
uv run --frozen pytest -q labs/22_selective/test_selective_setup.py
uv run --frozen python labs/22_selective/selective_demo.py
```

환경 검사 3개가 통과한다. 구현 전 데모는 다음 내용을 출력한다.

```text
B 33 Sample(case_id='F48', repeat=0, margin=18282, correct=True)
E 33 Sample(case_id='F48', repeat=0, margin=220463, correct=True)
labs/22_selective/selective.py의 build_curve를 작성해 주세요.
```

## 1. [selective.py](selective.py)의 build_curve 작성

함수는 **한 모델**의 관측값 `tuple[Sample, ...]`을 받아 보류 기준별 결과 `tuple[Point, ...]`을 반환한다. 데모가 두 모델을 따로 호출한다. 11건을 각 3번 실행한 자료에서 회차별 결과를 각각 한 행으로 센다. 같은 주문의 반복 측정은 서로 독립된 주문이 아니다.

### 입력 검증

입력은 Sample의 튜플이라고 가정한다. 다음 조건을 위반하면 `ValueError`를 발생시킨다.

| 필드 | 유효한 값 |
|---|---|
| case_id | 문자열. 양끝 공백을 `strip()`으로 제거하면 비어 있지 않아야 한다. 대소문자는 구분한다. |
| repeat | 0~4의 정수. 최대 5회 반복을 지원하며 회차가 연속일 필요는 없다. |
| margin | 0~2,000,000의 정수. 일반 상품과 신선식품의 코사인 유사도를 각각 백만 배해 반올림한 두 정수의 차이의 절댓값이다. |
| correct | 보류하기 전 1위가 기대 조항과 같았는지를 나타내는 bool 값. 정수 0과 1은 받지 않는다. |

- 정수 필드는 bool, 실수, 숫자 문자열을 허용하지 않는다. 같은 `(정리한 case_id, repeat)`가 중복되면 내용이 같아도 거부한다.
- 실제 받은 행만 센다. 입력 순서에 관계없이 같은 결과를 반환한다. 입력과 제공된 자료형은 수정하지 않는다. 빈 입력의 반환값은 빈 튜플 `()`이다.

### 어떤 보류 기준을 반환할까?

**margin이 cutoff보다 작을 때만 보류한다.** 두 값이 같으면 판정한다. 예를 들어 차이가 8인 행은 기준 8에서 판정하고 9에서 처음 보류한다.

1. 첫 결과는 기준 0에서 모든 행을 판정한 상태다.
2. 그 뒤에는 각기 다른 margin 값에 1을 더한 기준만 오름차순으로 한 번씩 포함한다. 같은 차이를 가진 행은 동시에 보류한다. 결과가 변하지 않는 중간 기준은 생략한다.
3. 마지막 결과는 전부 보류한 상태다. 최대 차이가 2,000,000이면 마지막 기준은 2,000,001이다.

비어 있지 않은 입력의 결과 개수는 서로 다른 차이의 개수에 1을 더한 값이다. 점수 범위 전체를 순회할 필요는 없다.

### 반환 필드

전체 행 수 N은 어느 기준에서든 고정한다. 아래에서 실패는 **자동 판정으로 정답을 내지 못한 경우**다. 보류 뒤 사람이 해결했는지는 이번 측정에 포함하지 않는다.

| Point 필드 | 의미 |
|---|---|
| cutoff | 보류 기준 정수 |
| answered | 보류하지 않은 건수 |
| correct | 판정한 건 중 정답 수 |
| wrong | 판정한 건 중 오답 수 |
| abstained | 보류 건수. 원래 정답과 오답 모두 포함한다. |
| coverage | 판정 가능 비율 = answered / N |
| accuracy | 판정한 건의 정확도 = correct / answered. answered가 0일 때만 `None` |
| failure_rate | 전체 기준 실패율 = (wrong + abstained) / N |

건수는 정수, 비율은 반올림하지 않은 0~1 범위의 float로 반환한다. 전부 보류하면 판정 가능 비율은 0.0, 정확도는 None, 전체 실패율은 1.0이다. 한 건이라도 판정하고 모두 틀렸다면 정확도는 0.0이다.

### 검산 예시

```python
rows = (
    Sample("A", 0, 8, True),
    Sample("B", 0, 4, False),
    Sample("C", 1, 2, True),
)
```

기대 반환값은 다음과 같다.

```python
(
    Point(0, 3, 2, 1, 0, 1.0, 2 / 3, 1 / 3),
    Point(3, 2, 1, 1, 1, 2 / 3, 1 / 2, 2 / 3),
    Point(5, 1, 1, 0, 2, 1 / 3, 1.0, 2 / 3),
    Point(9, 0, 0, 0, 3, 0.0, None, 1.0),
)
```

기준 5에서 A만 자동으로 판정한다. 정확도는 100%지만 세 요청 중 두 건을 보류했다.

## 2. [test_selective_custom.py](test_selective_custom.py)의 테스트 2개 작성

두 함수의 `raise NotImplementedError`를 직접 작성한 테스트로 교체한다. `from selective import Point, Sample, build_curve`로 가져올 수 있다.

- `test_tied_scores_move_together`에서 같은 차이를 가진 정답과 오답, 차이가 더 큰 다른 한 건을 만든다. 첫 두 행이 함께 보류되는지, 같은 기준이 중복되지 않는지 기준 목록과 건수로 검증한다.
- `test_higher_accuracy_can_hide_more_failures`에서 기준 0과 그보다 높은 기준을 비교한다. 오답과 정답을 모두 일부 보류한 뒤 적어도 한 건은 판정해야 한다. 정확도는 높아지고 판정 가능 비율은 낮아지며 전체 실패율은 높아지는 입력을 직접 만들고 세 변화를 모두 검증한다.

## 검증 및 제출

```bash
uv run --frozen ruff format labs/22_selective/selective.py labs/22_selective/test_selective_custom.py
uv run --frozen ruff check labs/22_selective
uv run --frozen pytest -q labs/22_selective/test_selective_contract.py
uv run --frozen pytest -q labs/22_selective
uv run --frozen python labs/22_selective/selective_demo.py
```

목표는 환경 검사 3개, 공개 검증 39개, 직접 작성한 테스트 2개로 총 44개 통과다. 작성 전 기본 CI에서는 실습 폴더의 환경 검사와 별도 API·화면 검사를 실행한다.

```bash
git branch --show-current
git add labs/22_selective/selective.py labs/22_selective/test_selective_custom.py
git diff --cached --stat
git commit -m "Measure selective accuracy, coverage and failure across score cutoffs"
git push -u origin practice/selective-22
```
