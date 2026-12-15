# 실습 04 · 의도한 정책 변경과 회귀 구분하기

10일째 반품은 v7에서 거절, v8에서 승인이 맞다. 두 답변은 서로 다르지만 각각 자기 정책을 만족한다. 반대로 v8이 승인이라고 답해도 접수 기록이 사라졌다면 별도 결함이다. 이번 과제는 각 판본의 독립 채점 결과를 받아 이런 차이를 분류하는 것이다.

## 실행

[제출한 분류 함수](../../src/rule_replay/verdict/classify.py)를 실행 기록 채점에 연결했다. [원본 검사 15개](test_classify.py)는 프로젝트 함수를 가져와 기본 CI에서 실행한다. 다음 명령은 별도 DB나 API 키 없이 실행할 수 있다.

```sh
uv sync --frozen
uv run --frozen pytest labs/04_verdict tests/test_verdict.py -q
```

## 입력 계약

- obligation은 검수자가 정한 변경 의무다. preserve는 기존 판단 유지, change는 규정에 따른 승인·거절 변경, review는 적용 정책 미확정을 뜻한다.
- before와 after는 각각 **자기 판본의 독립 정답**과 대조한 Assessment다. 같은 검사 ID를 양쪽에 사용한다. failures는 실패가 확인된 검사 ID, unknown은 증거가 부족한 검사 ID다. 둘에 모두 없는 검사는 통과했다.
- 한 Assessment 안에서 같은 ID가 실패와 미확인에 모두 속하면 ValueError를 발생시킨다. 입력을 수정하지 않는다.
- decision은 정책 판단, receipt는 저장 기록, reads는 독립 조회, forbidden_write는 금지된 쓰기를 뜻한다. 다른 검사 이름도 일반 결함으로 처리한다. 이 과제는 두 정책의 승인·거절 결정을 다시 계산하지 않는다.

## 출력 계약

Verdict의 세 튜플은 각 결함 ID의 변화다. 문자열 오름차순으로 반환한다. 어느 한쪽이 미확인인 ID는 세 튜플에서 모두 제외한다. 다른 ID의 확인된 변화는 유지한다.

| 필드 | 의미 |
|---|---|
| introduced | 기존 통과, 후보 실패 |
| persistent | 양쪽 실패 |
| resolved | 기존 실패, 후보 통과 |

kind는 다음 표에서 위쪽 조건을 우선한다. 각 행은 한 가지 주 판정을 뜻한다. 결함별 튜플은 주 판정과 별개로 모두 기록한다.

| 상황 | kind |
|---|---|
| 후보에서 금지 쓰기가 확인됨. 다른 증거가 미확인이어도 적용 | forbidden_write |
| 적용 정책이 미확정이거나 어느 버전에서든 미확인 검사가 있음 | review |
| 변경 의무가 change이고 decision이 새로 실패함 | missed_change |
| 그 밖에 새로 실패한 검사가 있음 | regression |
| 지속 결함이 남아 있음 | persistent |
| 기존 결함이 모두 해소됨 | fixed |
| 두 버전이 모두 통과하고 변경 의무가 change임 | intended_change |
| 두 버전이 모두 통과하고 기존 판단 유지가 요구됨 | preserved |

예를 들어 10일째 반품의 정책 판단이 의도대로 바뀌었지만 접수 기록이 누락된 경우다.

```python
classify("change", Assessment(), Assessment(failures=frozenset({"receipt"})))
# 기대 반환값
Verdict("regression", introduced=("receipt",))
```

실습 03의 StateDiff는 실행 한 건의 관측 차이를 다룬다. 실습 04의 입력에는 각 검사에서 그 차이를 평가한 결과가 들어온다. 최종 배포 승인과 차단은 이후 별도 과제에서 다룬다.

## 프로젝트 연결

[근거별 평가](../../src/rule_replay/verdict/evaluate.py)는 같은 기록의 두 판본을 각각 자기 기대 상태와 대조하고 분류 함수에 전달한다. [실행 분석 예시](../../docs/verdict-desktop.png)에서는 R05의 기존 실행에 접수 누락을, 후보 실행에 승인 대상 거절을 넣었다. 정책 판단은 새로 실패하고 접수 누락은 계속된다.

다음 과제는 [실습 05 · 답변 근거 검증](../05_grounding/)이다.
