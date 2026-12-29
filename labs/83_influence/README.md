# 실습 83 · 한 주문이 개선을 좌우할까?

[판정 감사](../../docs/results.md)에서 같은 주문을 다른 오류 조건으로 반복 실행했다. 원본 주문 하나를 통째로 제외해도 판본별 채점이 더 정확한지 확인한다. 이 분석은 표본의 민감도를 확인하는 도구다. 통계적 유의성이나 배포 자격을 판정하지 않는다.

## 먼저 실행하기

저장소 루트에서 시작한다. 파일은 이미 들어 있다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/83_influence/test_influence_setup.py
uv run --frozen python labs/83_influence/influence_demo.py
```

메모리 DB에서 원본 11건의 실행 24건을 읽는다. 별도 키나 서버는 필요 없다.

## 통합된 구현

[제출 함수](../../src/rule_replay/audit/influence.py)와 [자료형](../../src/rule_replay/audit/influence_inputs.py)을 실습과 판정 감사에서 함께 사용한다. [직접 작성한 두 테스트](test_influence_custom.py)는 전체 손실 우세와 한 원본에 집중된 개선을 검증한다. 아래는 제출 시 적용한 규칙이다.

### 입력과 계산

- 비어 있지 않은 튜플에 `Trial`만 허용한다. `id`와 `case_id`는 양끝에 공백이 없는 비어 있지 않은 문자열이다. 실행 `id`는 전체에서 유일해야 하며 원본 `case_id`는 반복 가능하다. 두 정답 여부는 정확히 `bool`이어야 한다. 하나라도 위반하면 판정 전에 `ValueError`를 발생시킨다.
- `previous_ok`와 `versioned_ok`는 각각 기존 기준과 판본별 기준의 정답 여부다. `False → True`는 개선 한 건, `True → False`는 손실 한 건이다. 같은 값이면 남은 실행 수에만 포함한다.
- 각 `case_id`를 한 번씩 선택해 해당 원본의 실행을 **모두** 빼고, 남은 실행에서 `Impact(제외한 원본 ID, 남은 실행 수, 개선 수, 손실 수)`를 구한다. 매번 전체 입력에서 다시 출발한다. 결과는 원본 ID 문자열 오름차순으로 정렬한 튜플이다. 입력 순서와 무관해야 한다.

### 상태 판정 순서

1. 원본이 하나뿐이면 `Stability("insufficient", ())`를 반환한다.
2. 전체 입력에서 개선 수가 손실 수 이하이면 `no_gain`이다.
3. 전체에서는 개선이 더 많지만 한 번이라도 제외 후 개선 수가 손실 수 이하가 되면 `fragile`이다.
4. 모든 제외 결과에서 개선 수가 손실 수보다 크면 `robust`다.

2~4는 모든 결과 행을 포함한다.

### 예시

```python
rows = (Trial("1", "A", False, True), Trial("2", "A", True, True), Trial("3", "B", True, True))
# 기대 출력
Stability("fragile", (Impact("A", 1, 0, 0), Impact("B", 2, 1, 0)))
```

A를 제외하면 B만 남고 두 방식의 정답 수가 같아진다.

## 작성 후 확인

```bash
uv run --frozen pytest -q labs/83_influence
uv run --frozen python labs/83_influence/influence_demo.py --assess
uv run --frozen ruff check labs/83_influence
uv run --frozen ruff format labs/83_influence/influence.py labs/83_influence/test_influence_custom.py
```

기본 CI가 실습의 테스트 21개를 모두 실행한다. [통합 테스트](../../tests/test_influence.py)에서 API와 원본 직접 제외 방식도 대조한다.
