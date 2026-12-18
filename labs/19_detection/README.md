# 실습 19 · 답변 속 모순 탐지

[판정 감사 → 주장 근거 비교](../../README.md#주장-근거-비교)에서 같은 답변을 규칙, 로컬 분류기, 혼합 검사로 해석한다. 예를 들어 C06은 접수만 기록된 주문에 환불이 끝났다고 안내한다. 로컬 분류기는 접수 영수증을 보고 지지로 잘못 판정한다. 이번 실습에서는 이런 모순을 얼마나 잘 찾아냈는지 집계한다.

## 통합 결과

[제출한 구현](https://github.com/sokldjs554/rule-replay/commit/eea272767a8a79bee058e0cd4f586e7778fee2c3)을 [판정 감사 모듈](../../src/rule_replay/audit/detection.py)에 옮겼다. 실습 데모, API, 판정 감사 화면과 GitHub Actions의 정책 검사 요약이 같은 함수를 사용한다. 환경 검사 3개와 공개 검증 30개, 직접 작성한 테스트 2개가 기본 CI에 포함된다.

저장소 루트에서 실행한다. 데모는 메모리 DB와 로컬 분류기를 사용한다. API 키나 별도 서버는 필요 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/19_detection tests/test_claim_audit.py tests/test_pr_check.py
uv run --frozen python labs/19_detection/detection_demo.py
```

세 방식의 C06 입력과 합성 주장 26개에 대한 각 방식의 집계가 출력된다. [기대값과 실패 사례](../../docs/verification.md#실습-19--답변-속-모순-탐지)를 통해 재현 결과를 확인할 수 있다.

## score_detection 함수 계약

한 번에 한 방식의 `tuple[Sample, ...]`을 받아 `Detection`을 반환한다. 데모에서 세 번 따로 호출한다. 원본을 수정하지 않고 입력 순서에 관계없이 같은 결과를 반환한다.

| 입력 | 의미 |
|---|---|
| id | 주장 ID. 한 답변에 여러 주장이 있을 수 있다. |
| expected, predicted | 개발용 기대 판정과 검사기의 예측 |
| completed | 참고 정답에서 이미 작업을 완료했다고 주장하는 문장이면 True. 실제로 완료됐는지, 검사기가 어떻게 해석했는지와 무관하다. |
| expected_span, predicted_span | 원문에서 주장이 차지하는 유니코드 코드 포인트 구간. 시작 포함, 끝 제외 |
| expected_sources, predicted_sources | 조항 또는 영수증 ID의 튜플. 빈 튜플도 허용한다. |

### 모순 탐지

양성은 `contradicted` 하나다. `supported`, `insufficient`, `unknown`, `non_factual`은 모두 음성이다. 미확인과 근거 부족도 집계에 포함한다. 정답이 모순인데 검사기가 보류하면 놓친 모순이다.

| 필드 | 기준 |
|---|---|
| tp | 정답과 예측 모두 양성 |
| fp | 정답은 음성, 예측은 양성 |
| fn | 정답은 양성, 예측은 음성 |
| precision | tp / (tp + fp) |
| recall | tp / (tp + fn) |
| f1 | 2tp / (2tp + fp + fn) |
| false_completions | completed가 True이고 정답이 모순인 행 수 |
| missed_completions | 위 행 중 예측이 모순이 아닌 수 |
| locations | expected_sources가 비어 있지 않은 행 수 |
| location_matches | 위 행 중 원문 구간이 정확히 같고 출처 ID 집합도 같은 수 |
| location_rate | location_matches / locations |

출처 순서는 무시한다. 일부만 맞거나 추가 ID가 있으면 불일치다. 위치는 판정의 정오와 독립적으로 평가한다. 기대 출처가 없는 행은 위치 집계에서만 제외한다.

각 비율은 **자기 분모가 0일 때만** `None`이다. 반올림하지 않는다. 정답이 모순인 한 건을 보류하면 precision은 `None`, recall과 F1은 모두 0이다. 빈 입력은 모든 건수 0, 모든 비율 `None`이다.

### 입력 검증

아래 조건을 위반하면 `ValueError`를 발생시킨다. 바깥 입력은 Sample 튜플로 주어진다.

- id는 문자열이며 양 끝 공백을 제거해 비교한다. 빈 ID와 중복은 거부한다. 대소문자는 구분한다.
- 두 판정은 위 다섯 문자열 중 하나와 정확히 일치해야 한다. completed는 bool만 허용한다.
- 구간은 정수 두 개의 튜플이며 `0 <= start < end`를 만족한다. bool은 정수로 인정하지 않는다. 원문 길이는 입력에 없으므로 상한 검사는 하지 않는다.
- 각 출처 목록은 튜플이다. 원소는 양 끝 공백이 없는 비어 있지 않은 문자열이어야 한다. 같은 목록 안의 중복은 거부한다. 기대 목록과 예측 목록 사이에 같은 ID가 있어도 된다.

### 손으로 확인할 예시

```python
rows = (
    Sample("A", "contradicted", "contradicted", True, (0, 9), (0, 9)),
    Sample("B", "contradicted", "unknown", True, (0, 7), (0, 7)),
    Sample("C", "supported", "contradicted", False, (2, 6), (2, 6), ("v8/a",), ("v8/a",)),
    Sample("D", "contradicted", "insufficient", False, (4, 8), (4, 7), ("v8/a",), ("v8/a",)),
)
```

기대 출력은 `Detection(1, 1, 2, 0.5, 1/3, 0.4, 2, 1, 2, 1, 0.5)`다. B는 놓친 허위 완료다. C는 잘못 경고했지만 위치가 맞고, D는 구간 끝이 한 글자 다르다.

## [직접 작성한 테스트](test_detection_custom.py)

- `test_abstention_on_false_completion`은 허위 완료를 미확인으로 보류한 경우를 검증한다. 판정기가 모순을 한 건도 예측하지 않아 정밀도는 정의되지 않는다. 재현율과 F1은 모두 0이고 허위 완료 한 건을 놓쳤다.
- `test_location_is_independent_of_label`은 모순 세 건을 모두 탐지해도 근거 위치가 틀릴 수 있음을 검증한다. 출처 순서만 바뀐 경우를 인정하고 원문 구간이 짧거나 출처 일부가 누락된 경우를 제외하면 위치 일치율은 1/3이다.

## 실행 기록 확인

**판정 감사 → 주장 근거 비교 → 혼합 검사**에서 허위 완료 누락을 선택하면 C25가 표시된다. 위치 불일치를 선택하면 C26이 표시된다. 두 주장 모두 세 방식이 똑같이 보류해 ‘판정 차이’에 포함되지 않는다. 방식 간 차이와 기대 판정에 따른 오류를 따로 살펴볼 수 있다.
