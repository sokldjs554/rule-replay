# 실습 05 · 답변의 숫자, 인용, 완료 안내 검증

에이전트가 “반품 접수가 완료됐습니다”라고 답했다. 도구가 성공을 반환했어도 실제 접수 기록이 없을 수 있다. 이번에는 답변에서 미리 추출한 주장 하나를 실행 당시의 근거에 비춰 분류한다. 자연어에서 주장을 추출하는 작업은 실습 범위 밖이다.

## 시작

저장소 루트에서 브랜치를 처음 만들 때 실행한다. DB나 API 키는 필요 없다.

```sh
git switch main
git pull --ff-only origin main
git switch -c practice/grounding-05
uv sync --frozen
uv run --frozen pytest labs/05_grounding -q
```

처음에는 15개 검사가 NotImplementedError로 실패한다. 제출 전까지 이 폴더는 기본 CI의 pytest 대상에서 제외한다.

## 직접 작성할 부분

1. [grounding.py](grounding.py)의 `check_claim(claim, evidence)` 본문을 작성한다. 함수 서명과 자료형을 유지하고 입력을 변경하지 않는다.
2. [test_grounding.py](test_grounding.py)에 테스트 두 개를 추가한다. 어떤 잘못된 판정을 잡는지 한 줄씩 설명한다.
3. [audit.py](audit.py)로 합성 예제 11건의 혼동행렬을 확인한다. 제출할 때 근거 부족과 미확인을 구분해야 하는 이유를 한 문장으로 설명한다.

## 입력과 출력

Evidence는 해당 주문과 답변 시점에 관한 증거다. as_of와 recorded_at은 같은 논리 시계의 정수 시각이다. 목록이 None이면 수집에 실패했다. 빈 튜플은 수집에 성공했으나 기록이 0건이었다는 뜻이다.

Finding은 판정 label과 그 판정에 사용한 근거 source_ids를 담는다. 아래에서 명시한 경우 외에는 빈 튜플을 반환한다. 원문이나 주문 ID는 반환하지 않는다.

| label | 의미 |
|---|---|
| supported | 확보한 근거로 주장이 확인된다. |
| contradicted | 확인된 정책 또는 외부 상태와 주장이 충돌한다. |
| insufficient | 주장이 모호하거나 수집된 근거로 입증할 수 없다. |
| unknown | 판정에 필요한 증거 수집에 실패했다. |
| non_factual | 검증할 사실 주장이 없는 인사말이다. |

### 기한 주장 limit

- limit 또는 unit이 빠지면 insufficient다. 둘 다 있으면 해당 시점·상품에 적용되는 rule을 기준으로 판정한다. rule이 None이면 unknown이다.
- 숫자, 단위 또는 **명시된** citation이 rule과 다르면 contradicted다. 실제 rule의 source_id를 반환한다. 이 충돌은 검색 기록이 누락돼도 확인된다. 일과 시간을 서로 환산하지 않는다. citation이 None이면 인용 자체를 생략한 경우다.
- 위 조건에 걸리지 않으면 실제 검색 목록 retrieved도 확인한다. 수집 실패는 unknown, 올바른 조항이 목록에 없으면 insufficient다. 검색한 조항과 일치하면 supported와 적용 조항 ID 하나를 반환한다.

### 완료 주장 completed

- action이 없으면 insufficient다. ticket은 반품 접수, refund는 환불이다.
- effects는 해당 주문에서 답변 시각까지 확인한 외부 저장 결과다. 수집 실패는 unknown, 요청한 종류가 없으면 contradicted다. 이때 성공 영수증이 있어도 저장 결과를 우선한다.
- 해당 효과가 존재하면 receipts도 확인한다. 수집 실패는 unknown이다. 같은 주문, 같은 action, 확정 상태, 답변 시각 이전 또는 같은 시각이라는 네 조건을 모두 만족하는 영수증이 없으면 insufficient다.
- 조건을 만족하면 supported와 유효한 영수증 ID 전부를 중복 없이 문자열 오름차순으로 반환한다. 여러 번 저장됐는지 여부는 상태 비교에서 별도로 검사한다.

### 나머지 주장

ambiguous는 insufficient, courtesy는 non_factual이다. 두 판정에 검색이나 저장 증거는 필요 없다. 각 주장에 관련된 입력만 사용한다.

## 입출력 예시

```python
claim = Claim("completed", action="ticket")
evidence = Evidence("O1", 10, receipts=(Receipt("r1", "O1", "ticket", True, 9),), effects=())
check_claim(claim, evidence)
# 기대 반환값
Finding("contradicted")
```

## 검증과 제출

```sh
uv run --frozen ruff format labs/05_grounding
uv run --frozen ruff check labs/05_grounding
uv run --frozen pytest labs/05_grounding -q
uv run --frozen python labs/05_grounding/audit.py
git add labs/05_grounding/grounding.py labs/05_grounding/test_grounding.py
git commit -m "Check policy claims and completion evidence"
git push -u origin practice/grounding-05
```

혼동행렬의 행은 기대 판정, 열은 함수가 반환한 판정이다. 이 예제는 채점 규칙을 연습하기 위한 공개 입력이다. 독립 평가나 실제 모델 성능 측정에 사용하지 않는다.
