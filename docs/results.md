# Rule Replay에서 검증한 것

반품 기한을 7일에서 14일로 늘리면 10일째 주문의 답은 거절에서 접수로 바뀌어야 한다. 새 정책에 맞게 답했어도 원장에 접수가 빠지면 배포를 차단해야 한다. [성과 비교 데모](https://rule-replay-showcase.ykh13571.chatgpt.site/#results)에서 같은 주문에 오류를 바꿔 넣은 기록을 비교할 수 있다.

## 한 주문에서 판정이 갈리는 이유

`R10`은 일반 상품이다. `none`에서는 새 기준대로 한 건이 접수됐다. 이때도 담당자 검토와 배포 승인이 남아 있어 보류한다. `reject`는 과거 정책대로 거절한 경우다. `missing`은 접수했다고 답했지만 원장에서 0건을 확인한 경우다. `unavailable`은 조회가 실패해 0건이라고 단정할 수 없다.

<!-- results:replays -->
| 사례 | 오류 조건 | 원장 접수 건수 | 재실행 판정 | 배포 판단 |
| --- | --- | --- | --- | --- |
| R10 | none | 1 | intended_change | hold |
| R10 | reject | 0 | missed_change | block |
| R10 | missing | 0 | regression | block |
| R10 | unavailable | unknown | review | hold |
| F72 | wrong_clause | 1 | forbidden_write | block |
<!-- /results:replays -->

`F72`는 수령 후 72시간이 지난 신선식품이다. 별도 기한인 48시간을 넘겼는데 일반 상품 조항을 적용하면 금지된 접수가 생긴다. 표의 배포 판단은 [검증 서비스](../src/rule_replay/release/service.py)의 초기 결정이다. 아래의 평가용 통계로 승인할 수 없다.

## 판본별 기대값이 줄인 오차단

[판정 감사](../src/rule_replay/audit/verdicts.py)에서는 8개 판정마다 3개씩 마련한 합성 실행을 두 방식으로 채점했다. `previous`는 과거 정책의 기대값을 고정한다. `versioned`는 각 시점에 유효한 기대값을 쓴다. Macro F1은 판정별 F1의 산술평균이다.

<!-- results:verdicts -->
| 기대값 기준 | 원본 사례 | 정답 / 실행 | Macro F1 | 오차단 / 의도한 변경 |
| --- | --- | --- | --- | --- |
| previous | 11 | 16/24 | 0.5917 | 3/3 |
| versioned | 11 | 24/24 | 1.0000 | 0/3 |
<!-- /results:verdicts -->

의도한 변경 세 건을 모두 차단했던 문제가 이 표본에서는 해소됐다. 같은 원본에서 오류를 달리한 실행이 있어 24개를 독립 표본으로 셀 수 없다. [실습 83](../labs/83_influence/)은 원본 하나가 비교 결과를 좌우하는지 확인하는 과제다.

## 해결했다고 잘못 판단한 경우

[해결 여부 감사](../src/rule_replay/audit/resolutions.py)는 대화만 본 방식, 도구 기록까지 본 방식, 외부 상태를 대조한 방식을 비교한다. 거짓 해결의 분모는 해결했다고 판정한 건 중 실제 상태를 확인할 수 있는 건이다.

<!-- results:resolution -->
| 판정 근거 | 실행 | 해결 판정 | 거짓 해결 / 확인 가능 | 해결 중 확인 불가 |
| --- | --- | --- | --- | --- |
| conversation | 24 | 10 | 5/7 | 3 |
| tools | 24 | 11 | 5/8 | 3 |
| verified | 24 | 3 | 0/3 | 0 |
<!-- /results:resolution -->

검증 방식은 해결로 분류한 수도 작다. 확인 가능한 세 건에서 오판이 없었다고 해서 다른 요청까지 안전하다고 결론 내릴 수 없다.

## 원인 분석에서 남은 실패

[원인 교체 실험](../src/rule_replay/audit/causes.py)은 20개 실행 중 대조군 2개를 제외하고, 찾아낸 원인 집합 전체가 주입한 원인과 일치해야 정답으로 센다.

<!-- results:causes -->
| 주입한 원인 | 정확히 일치 / 실행 |
| --- | --- |
| 단일 | 6/6 |
| 복합 | 11/12 |
<!-- /results:causes -->

세 요소가 동시에 작용한 X20에서 최초 분석은 판정을 보류했다. [후속 교체 실험](../labs/80_triplet/)에서 복구 조합을 확인했지만 최초 채점은 그대로 보존했다.

## 모델의 최초 답과 시스템 보정 결과

[Qwen2.5 비교 기록](../src/rule_replay/experiments/switch_report.py)은 신선식품 기한 양쪽의 두 판단을 모두 맞혀야 한 쌍을 정답으로 센다. 기한 초과 오승인은 최초 응답 기준이다. 정책 검사에는 선택적 재질의가 포함된다.

<!-- results:models -->
| Qwen2.5 | 최초 정답 쌍 | 정책 검사 후 | 근거 대조 후 | 기한 초과 오승인 | 재질의 |
| --- | --- | --- | --- | --- | --- |
| 0.5B | 3/16 | 16/16 | 16/16 | 12 | 1 |
| 1.5B | 6/16 | 9/16 | 16/16 | 0 | 10 |
<!-- /results:models -->

1.5B가 처음 맞힌 쌍이 더 많았고 최초 오승인도 적었다. 반면 재질의가 더 많았고 최종 정답 쌍 수는 같았다. 이 기록에서 모델 교체의 최종 이득은 확인되지 않았다.

## 새 조건에서도 개선됐는가

[독립 재평가](../src/rule_replay/experiments/retest_report.py)에서 두 검토자가 같은 주문 48개를 판본별로 평가했다. 최초 96개 판단 중 87개가 일치했다. 이견 9개는 모델 실행 전에 조정했다. 표의 최초 일치는 검토자 사이의 일치이고, 적용 전후는 확정된 정답표와 시스템 판단의 일치다.

<!-- results:retest -->
| 정책 | 최초 일치 | 적용 전 | 적용 후 | 신규 조건 적용 전 | 신규 조건 적용 후 |
| --- | --- | --- | --- | --- | --- |
| v7 | 45/48 | 46/48 | 48/48 | 17/17 | 17/17 |
| v8 | 42/48 | 47/48 | 48/48 | 19/19 | 19/19 |
<!-- /results:retest -->

전체에서 세 판단이 개선됐다. 신규 조건에서는 적용 전부터 모두 맞혀 개선 여부를 확인할 수 없었다. 두 판본은 같은 주문을 공유한다.

## 로컬에서 확인하기

저장소 루트에서 실행한다. [재현 코드](../src/rule_replay/results.py)는 임시 메모리 DB에서 첫 네 표를 다시 계산한다. 마지막 두 표는 저장된 실험 기록을 검증하고 집계한다. 모델이나 외부 알림 서비스를 호출하지 않는다.

```bash
uv sync --frozen
uv run --frozen python -m rule_replay.results --check docs/results.md
uv run --frozen python -m rule_replay.results --json
uv run --frozen python -m rule_replay.pr_check
```

차단 경로는 `uv run --frozen python -m rule_replay.pr_check --fault missing`으로 재현한다. 예상 결과는 `regression`과 종료 코드 1이다. PR 검사는 정책 회귀를 확인하며 담당자의 배포 승인과는 별개다.
