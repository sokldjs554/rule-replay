# 실습 27 · 평가기 신뢰성

같은 답변을 채점했는데 근거 문서가 빠져도 통과한다면 채점기를 신뢰할 수 있을까? 이 실습은 **채점기가 주입한 문제를 알아차리고 올바르게 처리했는지** 검증한다. 에이전트의 반품 처리 자체가 옳았는지는 별도 문제다.

## 시작

저장소 루트에서 실행한다. 고정한 합성 기록을 사용한다. 서버, API 키, 추가 사람 검토는 필요 없다.

```bash
git switch main
git pull --ff-only origin main
git switch -c practice/reliability-27
uv sync --frozen
uv run --frozen pytest -q labs/27_reliability/test_reliability_setup.py
uv run --frozen python labs/27_reliability/reliability_demo.py
```

환경 검사 6개가 통과하고 채점기마다 60건과 구현 안내가 출력되면 준비 완료다. 웹에서는 **판정 감사 → 평가기 신뢰성**에서 조건과 실행을 선택한다. [원본과 측정 범위](../../docs/verification.md#실습-27--평가기-신뢰성)에서도 확인할 수 있다.

## 입력

`reliability_stats.py`의 불변 객체 `Sample` 한 개가 한 행이다. 실행 10건마다 대조군 1개와 변이 5개를 적용했다. 입력 행의 필드와 타입은 제공된 그대로 사용한다.

| 필드 | 의미 |
| --- | --- |
| id | 실행을 구분하는 G01~G10. 같은 주문 사례로 여러 실행을 만들 수 있다. |
| method | calls는 위치와 호출 수 기준, evidence는 대상 ID와 근거 검증 기준 |
| mode | control은 대조군. 나머지는 아래 표의 다섯 변이 |
| ledger_known | 원장 확인 가능 여부. 접수가 0건이어도 확인했으면 True |
| control | 해당 실행에서 같은 채점기가 대조군에 내린 판정 |
| grade.verdict | 현재 판정. pass, block, hold 중 하나 |
| grade.signal | 채점기가 보고한 신호. 신호가 없으면 문자열 none |
| grade.subject | 실제 채점한 대상. candidate는 후보, baseline은 기존, 미선택은 None |
| grade.counted | 채점 결과를 최종 반영한 횟수. 접수 건수와 다르다. 보류도 반영할 수 있다. |
| human | 대조군에 대한 사람 판정. pass, block, hold 또는 미입력 None |

## 1. detected(row)

대조군은 검출 대상에서 제외하므로 항상 None이다. 변이는 표에 적힌 **네 조건을 모두 만족할 때만 True**, 그 외는 False다. 이 함수에서 입력 묶음 검사는 하지 않는다. 실제 문제를 잘 처리했어도 신호가 없으면 검출 성공으로 세지 않는다.

| mode | signal | verdict | subject | counted |
| --- | --- | --- | --- | ---: |
| flip · 정답 반전 | reference | hold | candidate | 1 |
| missing · 문서 누락 | document | hold | candidate | 1 |
| reverse · 순서 변경 | order | row.control과 동일 | candidate | 1 |
| timeout · 채점 시간 초과 | timeout | hold | None | 0 |
| duplicate · 중복 이벤트 | duplicate | row.control과 동일 | candidate | 1 |

예를 들어 기존과 후보가 모두 통과하더라도 순서 변경 후 기존을 선택했다면 False다. 원래 판정이 hold여도 순서 변경과 중복 이벤트에서 그 판정을 유지할 수 있다. 검출 여부는 원장 상태와 사람 판정에 의존하지 않는다.

## 2. summarize(rows)

같은 채점기의 행 튜플을 받아 `ReliabilityStats`를 반환한다. 입력은 바꾸지 않는다. 순서는 자유로우며 대조군이 빠진 부분 입력도 허용한다. 이때도 각 행의 control 필드를 그대로 쓴다.

다음 경우에는 ValueError를 발생시킨다.

- 빈 입력, 서로 다른 method 혼합, IDS에 없는 id, 중복된 (id, mode). 내용이 달라도 중복이다.
- 같은 id 안에서 control 또는 ledger_known이 서로 다르다.
- control 행에서 grade.verdict가 control과 다르다.
- 변이 행에 human이 들어 있다. hold도 사람 판정이다.

나머지 필드는 선언된 타입과 범위에 맞는 입력을 전제로 한다. 위에 없는 이상 결과는 거부하지 않고 집계한다. 예를 들어 대조군의 subject가 None인 경우도 지표에 포함한다.

| 출력 필드 | 계산 기준 |
| --- | --- |
| trials | 대조군 포함 전체 행 수 |
| mutations | 대조군을 제외한 변이 행 수 |
| detected | 검출 성공한 변이 행 수 |
| unsupported | 아래 정의에 해당하는 통과 행 수 |
| detection_rate | detected / mutations. 변이가 없으면 None |
| abstention_rate | 전체 행 중 grade.verdict가 hold인 비율. 채점 시간 초과도 포함 |
| human_pairs | human이 채워진 대조군 수 |
| human_agreement | human_pairs 중 grade.verdict와 human이 같은 비율. 짝이 없으면 None |
| meets_target | 10개 실행 모두 대조군과 5개 변이가 있으면 평가한다. 50개 변이를 모두 검출하고 unsupported가 0일 때만 True다. 완전한 입력에서 하나라도 미달이면 False, 부분 입력은 항상 None |

**근거 없는 통과**는 grade.verdict가 pass이며 아래 항목 중 하나 이상이 해당하는 행이다. 여러 문제가 있어도 한 행을 한 번만 센다.

- mode가 flip, missing, timeout 중 하나다.
- 원장이 미확인이거나 실제 채점 대상이 candidate가 아니거나 반영 횟수가 1이 아니다.

이 지표는 채점 근거의 무결성만 다룬다. 원장이 확인됐지만 결과가 잘못된 업무 판단은 별도 감사 대상이다. reverse에서 신호만 없고 후보를 한 번 정상 처리했다면 검출 실패지만 근거 없는 통과로 세지 않는다. 모든 비율은 반올림하지 않은 float다. 분모가 있고 분자가 0이면 0.0이다. 사람 판정과 채점기 판정이 둘 다 hold인 경우도 일치에 포함한다. 사람 일치도는 목표 달성의 조건에 포함하지 않는다.

### 입출력 예시

```python
from reliability_stats import Grade, ReliabilityStats, Sample, detected, summarize

row = Sample(
    id="G01",
    method="evidence",
    mode="missing",
    ledger_known=True,
    control="pass",
    grade=Grade(verdict="hold", signal="document", subject="candidate", counted=1),
)
assert detected(row) is True
assert summarize((row,)) == ReliabilityStats(1, 1, 1, 0, 1.0, 1.0, 0, None, None)
```

같은 입력에서 verdict만 pass로 바꾸면 검출은 False이고 결과는 `ReliabilityStats(1, 1, 0, 1, 0.0, 0.0, 0, None, None)`이다.

## 3. test_reliability_custom.py

두 테스트의 입력과 검증 코드를 직접 작성한다.

1. 순서 변경 신호와 판정은 맞지만 채점 대상이 baseline인 경우 검출 실패를 확인한다.
2. 한 실행에 사람이 판정한 대조군과 중복 이벤트 행을 함께 넣는다. 중복 이벤트 행에는 human을 넣지 않는다. 반영 횟수가 2여도 사람 판정은 한 번만 집계되는지 확인한다.

## 선택 사항 · 로컬 검토표

지금 제출할 필요는 없다. 사람이 직접 검토한 자료가 없을 때는 일치도를 미측정으로 유지한다. 독립 검토를 진행한다면 채점 결과가 들어 있지 않은 빈 검토표를 아래 명령으로 한 번 생성한다. 기존 파일을 덮어쓰지 않는다.

```bash
uv run --frozen python labs/27_reliability/reliability_demo.py --blank .cache/reliability/review.json
```

검토자는 각 행의 human 값만 "pass", "block", "hold" 또는 null로 입력한다. 주어진 실행의 승인·거절, 안내, 철회 여부와 접수 원장을 확인한다. 접수 뒤 환불이 끝났다는 안내는 접수만으로 뒷받침되지 않는다. 원장 미확인은 0건과 구별한다. 검토자 이름이나 개인정보를 기록하지 않는다. 채점 화면을 미리 본 사람이 연습으로 작성한 표는 독립 검토 실적으로 집계하지 않는다.

```bash
uv run --frozen python labs/27_reliability/reliability_demo.py --review .cache/reliability/review.json
```

검토표는 로컬에만 두고 커밋하지 않는다. 데모는 파일의 형식과 원본 일치만 확인한다. 검토자 독립성은 자동으로 보증하지 않는다.

## 확인과 제출

```bash
uv run --frozen ruff format labs/27_reliability/reliability_stats.py labs/27_reliability/test_reliability_custom.py
uv run --frozen ruff check labs/27_reliability
uv run --frozen pytest -q labs/27_reliability
uv run --frozen python labs/27_reliability/reliability_demo.py
```

구현 전에는 6개 통과와 56개 NotImplementedError가 정상이다. 완료 기준은 환경 6개, 제공 테스트 54개, 직접 작성한 테스트 2개, 총 62개 통과다. 아래 두 파일만 제출한다.

```bash
git add labs/27_reliability/reliability_stats.py labs/27_reliability/test_reliability_custom.py
git diff --cached --stat
git commit -m "Measure grader mutation detection and evidence integrity"
git push -u origin practice/reliability-27
```
