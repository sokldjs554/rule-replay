# 실습 18 · 정상 변경과 회귀 구별하기

같은 합성 실행 24건을 두 기준으로 채점한다. 구정책 고정 방식은 후보도 v7의 기대 결과로 평가한다. 판본별 방식은 기존 실행에 v7, 후보 실행에 v8을 적용한다. 예를 들어 구매 10일째의 정상 접수가 첫 방식에서는 금지된 쓰기, 두 번째 방식에서는 의도한 변경으로 분류된다. 이번 실습에서는 각 방식의 오분류를 집계한다.

## 시작하기

저장소 루트에서 실행한다. 별도 서버나 API 키는 필요 없다. 데모는 실행할 때마다 메모리 DB를 사용한다.

```bash
git switch main
git pull --ff-only origin main
git switch -c practice/confusion-18
uv sync --frozen
uv run --frozen pytest -q labs/18_confusion/test_confusion_setup.py
uv run --frozen python labs/18_confusion/confusion_demo.py
```

환경 검사 3개가 통과하면 준비가 끝난다. 데모에서 두 방식의 첫 입력을 확인한다. 구현 전에는 마지막 줄에 함수 작성 안내가 나온다.

```text
Sample(id='V01', expected='intended_change', predicted='forbidden_write')
Sample(id='V01', expected='intended_change', predicted='intended_change')
```

## 1. [confusion.py](confusion.py)의 score_verdicts 작성

입력은 **한 방식**으로 채점한 `tuple[Sample, ...]`이다. 두 방식은 데모에서 따로 호출한다. 같은 주문이라도 결함이 다른 실험은 각기 다른 ID를 가진다. 집계 단위는 주문 번호 R10이 아니라 실험 ID V01이다.

- `id`가 문자열이 아니거나 양 끝 공백을 제거한 값이 비거나 중복되면 `ValueError`를 발생시킨다. 대소문자는 구분한다.
- `expected`는 미리 정한 기대 판정, `predicted`는 채점 결과다. 둘 중 하나라도 `LABELS`에 정확히 일치하지 않으면 `ValueError`를 발생시킨다. 판정 문자열의 공백이나 대소문자는 바꾸지 않는다.
- 입력 순서와 무관하게 `Metrics`를 반환한다. 입력을 수정하거나 고정 사례의 답을 코드에 넣지 않는다.

행과 열, F1의 순서는 모두 `LABELS`를 따른다.

| 인덱스 | 판정 | 의미 | 예측 시 차단 여부 |
|---|---|---|---|
| 0 | preserved | 정상 유지 | 통과 |
| 1 | intended_change | 의도한 변경 | 통과 |
| 2 | missed_change | 필수 변경 누락 | 차단 |
| 3 | regression | 신규 회귀 | 차단 |
| 4 | fixed | 기존 결함 수정 | 통과 |
| 5 | persistent | 기존 결함 지속 | 차단 |
| 6 | review | 검토 필요 | 보류 |
| 7 | forbidden_write | 금지된 쓰기 | 차단 |

| 반환 필드 | 계산 기준 |
|---|---|
| matrix | 8×8 정수 튜플의 튜플. 행은 기대 판정, 열은 예측 판정. 해당 조합의 표본 수를 기록한다. |
| f1 | 길이 8인 튜플. 각 판정의 F1은 `2TP / (2TP + FP + FN)`이다. TP는 해당 판정을 맞힌 수, FP는 잘못 예측한 수, FN은 놓친 수다. 분모가 0일 때만 `None`이다. |
| macro_f1 | 정의된 F1의 산술평균. 0점은 포함하며 정의된 값이 없으면 `None`이다. |
| intended | 기대 판정이 `intended_change`인 표본 수 |
| false_blocks | 위 표본 중 예측이 차단에 해당하는 수 |
| false_block_rate | `false_blocks / intended` 비율. 분모가 0이면 `None`이다. |

빈 입력도 허용한다. 건수는 모두 0이고 모든 F1과 두 집계 지표는 `None`이다. 소수는 반올림하지 않는다. 검토 보류도 혼동행렬에 포함한다. 기대 판정과 다르면 오분류지만 차단에는 넣지 않는다.

### 손으로 검산할 예시

| ID | expected | predicted |
|---|---|---|
| A | intended_change | intended_change |
| B | intended_change | forbidden_write |
| C | intended_change | review |
| D | preserved | preserved |

행렬에서 `[0][0]`, `[1][1]`, `[1][7]`, `[1][6]`만 각각 1이다. F1은 `(1.0, 0.5, None, None, None, None, 0.0, 0.0)`이고 macro F1은 0.375다. 정상 변경 3건 중 B만 차단됐으므로 오차단율은 1/3이다.

## 2. [test_confusion_custom.py](test_confusion_custom.py)의 두 테스트 작성

1. `test_class_imbalance`에서 다수 판정이 전체 정확도를 높여도 소수 판정을 놓치면 macro F1이 낮아지는 사례를 만든다. 직접 계산한 기대값과 비교한다.
2. `test_hold_and_block_are_distinct`에서 정상 변경 하나를 검토로 보류한 경우와 차단한 경우를 비교한다. 두 예측 모두 오분류이며 오차단 건수와 비율이 다름을 검증한다.

별도 패키지 설치 없이 `from confusion import Sample, score_verdicts`로 가져올 수 있다. 소수 비교에는 `pytest.approx`를 권장한다.

## 검증과 제출

```bash
uv run --frozen pytest -q labs/18_confusion/test_confusion_contract.py
uv run --frozen pytest -q labs/18_confusion
uv run --frozen python labs/18_confusion/confusion_demo.py
uv run --frozen ruff check labs/18_confusion
uv run --frozen ruff format labs/18_confusion/confusion.py labs/18_confusion/test_confusion_custom.py
```

기본 목표는 공개 검증 22개, 환경 검사 3개, 직접 작성한 테스트 2개로 총 27개 통과다. 기본 CI는 실습 18 중 환경 검사만 실행하므로 제출 전에 반드시 실습 폴더 전체를 지정한다. 합성 사례에 대한 결과는 개발용 검증에만 사용한다.

```bash
git add labs/18_confusion/confusion.py labs/18_confusion/test_confusion_custom.py
git diff --cached --stat
git commit -m "Compute verdict confusion matrix and false block rate"
git push -u origin practice/confusion-18
```
