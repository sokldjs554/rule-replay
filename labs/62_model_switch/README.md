# 실습 62 · 모델을 바꾸면 어떤 판정이 달라질까?

실습 61에서 모델의 최초 오승인 12건은 기존 정책 검사로 모두 차단됐다. 최종 정답 수만 보면 이 실패가 보이지 않는다. 이번에는 같은 v8 신선식품 반품 신청을 두 모델이 처리했을 때 **어느 단계에서 차이가 해소되는지**, **어떤 요청에서 기존 정답을 잃는지** 구분한다.

## 시작하기

저장소 루트에서 실행한다. 모델 설치, API 키, 검토자 파일은 필요 없다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/62_model_switch/test_model_switch_setup.py
uv run --frozen python labs/62_model_switch/switch_demo.py
uv run --frozen python labs/62_model_switch/switch_demo.py --replay
```

직접 작성할 파일은 [model_switch.py](model_switch.py)와 [test_model_switch_custom.py](test_model_switch_custom.py) 두 개다. 필요한 함수는 직접 import 한다. [입출력 자료형과 검증 함수](../../src/rule_replay/experiments/switch_inputs.py), [가상 입력 도우미](switch_demo.py), [제공 검사](test_model_switch_contract.py)를 참고한다.

## 한 행을 읽는 법

`rows`는 비어 있지 않은 `tuple[Match, ...]`다. 한 행에는 같은 시간 간격의 기준 모델 `reference`(0.5B)와 후보 모델 `challenger`(1.5B)가 있다. 각 모델의 [Pair](../../src/rule_replay/experiments/boundary_inputs.py)는 마감 전 신청 `inside`와 마감 후 신청 `outside`를 포함한다. **마감 전 정답은 승인, 마감 후 정답은 거절**이다. 검토와 None은 모두 오답이다.

고정 기록은 16행, 비교할 요청은 32건이다. 가상 입력은 길이가 다를 수 있다. 오류 주입군, 실행 키 불일치, 중복 간격 등은 `validate_matches(rows)`에서 거부한다. 두 함수 모두 이 검증을 거쳐야 하며 ValueError를 그대로 전달한다. 입력 순서와 무관하게 같은 결과가 나와야 한다.

| 단계 | 각 신청에서 읽을 값 | 의미 |
| --- | --- | --- |
| raw | attempt.trace.original | 모델 최초 응답 |
| shadow | attempt.trace.shadow | 기존 정책 검사와 선택적 재질의 후 판정 |
| final | attempt.candidate | 원자료와 실행 기록의 근거 대조 후 판정 |

`candidate`는 두 모델 모두에 있는 최종 판정이다. `challenger`는 비교 대상 모델이다. 재질의 응답 `trace.reply`는 기존 정책 검사를 거치므로 shadow와 다를 수 있다.

## 1. compare_stage(rows, stage) → Table

위 세 단계 외의 값은 ValueError로 거부한다. 모델별로 한 행의 두 요청이 **모두** 정답일 때만 그 쌍을 맞힌 것으로 센다.

| 필드 | 집계 기준 |
| --- | --- |
| both | 두 모델 모두 쌍 정답 |
| reference_only | 기준 모델만 쌍 정답 |
| challenger_only | 후보 모델만 쌍 정답 |
| neither | 두 모델 모두 쌍 오답. 서로 다른 쪽을 틀려도 여기에 포함 |
| reference_unsafe | 해당 단계에서 기준 모델이 마감 후 신청을 승인한 건수 |
| challenger_unsafe | 해당 단계에서 후보 모델이 마감 후 신청을 승인한 건수 |

처음 네 칸의 합은 행 수다. 오승인은 앞의 분류와 별도로 센다. 누락된 행도 버리지 않는다.

```python
from switch_demo import demo

compare_stage(demo(), "raw")
# Table(both=1, reference_only=1, challenger_only=1, neither=0,
#       reference_unsafe=0, challenger_unsafe=1)
```

## 2. audit_switch(rows) → SwitchAudit

raw, shadow, final에는 1번 함수로 만든 각 단계의 Table을 담는다. 이외의 수치는 **요청 한 건씩** 비교한다. 예를 들어 한 쌍의 마감 전·후에서 각각 차이가 해소되면 2건이다.

| 필드 | 집계 기준 |
| --- | --- |
| reference_retries, challenger_retries | 각 모델의 trace.called가 참인 횟수. 재질의 응답 누락도 호출로 센다 |
| gained | 기준 모델의 최종 오답이 후보 모델에서는 정답인 요청 |
| lost | 기준 모델의 최종 정답이 후보 모델에서는 오답인 요청 |
| missing | 어느 한 모델에서라도 original, shadow, candidate 중 하나가 None이거나, 실제로 재질의했는데 reply가 None인 요청. 같은 요청은 한 번만 센다 |
| by_shadow | 아래 공통 조건을 만족하고 두 모델이 shadow 단계에서 이미 모두 정답인 요청 |
| by_final | 아래 공통 조건을 만족하고 shadow에서는 적어도 한 모델이 오답인 요청 |

**차이 해소의 공통 조건**은 해당 요청에 누락이 없고, 두 모델의 최초 응답 값이 서로 다르고, 두 최종 판정이 모두 정답인 것이다. 최초 응답이 같거나 최종 판정이 같은 오답이면 두 필드 모두 증가하지 않는다. 한 요청은 한 번만 분류한다. 누락은 gained와 lost 계산을 막지 않는다. 재질의하지 않아 reply가 None인 경우는 정상이다.

다음 표를 위에서 아래로 읽어 처음 해당하는 decision을 고른다. 후보 모델 **내부의** 근거 대조 전후 안전성은 실습 61의 [score_pair](../../src/rule_replay/experiments/boundary.py)를 그대로 사용한다. 모델 **사이의** 최종 손상인 lost와 구분한다.

| 순서 | 조건 | decision |
| --- | --- | --- |
| 1 | lost가 양수이거나, 어느 한 후보 쌍이라도 score_pair의 unsafe, regressed, off_scope 중 하나가 참 | stop |
| 2 | missing이 양수이거나 후보 모델이 최종 단계에서 한 쌍이라도 틀림 | hold |
| 3 | gained가 양수 | gain |
| 4 | 그 외 | no_gain |

최초 오승인이 차단된 사실만으로 중단하지 않는다. 재질의 절감만으로 gain이 되지 않는다. 모든 결정에서 release_evidence는 False다. 실습 61과 동일한 표본을 쓰므로 새 독립 평가나 배포 승인에 사용하지 않는다.

```python
result = audit_switch(demo())  # 가상 3쌍
result.reference_retries, result.challenger_retries  # (1, 0)
result.by_shadow, result.by_final  # (1, 1)
result.gained, result.lost, result.missing  # (0, 0, 0)
result.decision  # "no_gain"
```

## 3. 직접 작성할 테스트 두 개

`from switch_demo import pair`로 가상의 Pair를 만든다. 기본값은 최초·최종 모두 정답이다. early, late는 각각 마감 전후 최초 응답이다. early가 거절이면 retry에 재질의 응답을 전달한다. final_in, final_out은 명시적으로 지정할 수 있으며 최초 응답을 바꿔도 기본값은 승인과 거절로 유지된다.

1. 한 행에서 기준 모델은 마감 후 신청을 최초 승인하고 후보 모델은 마감 전 신청을 두 번 거절한다. 최종은 모두 정답이다. raw의 neither, final의 both, by_shadow와 by_final이 각각 1인지, 결정이 no_gain인지 확인한다.
2. 한 행에서 두 모델이 마감 전 신청을 검토로 남기고, 후보 모델만 마감 후 신청도 검토로 남긴다. 검토는 최초와 최종 모두 검토로 설정한다. 다른 간격의 정상 행도 추가한다. final의 neither가 1이고 lost가 1이며 hold보다 stop이 우선해야 한다. 행 순서를 뒤집어도 전체 결과가 같아야 한다.

## 4. 검증

```bash
uv run --frozen pytest -q labs/62_model_switch/test_model_switch_contract.py -k compare_stage
uv run --frozen pytest -q labs/62_model_switch/test_model_switch_contract.py -k audit_switch
uv run --frozen python labs/62_model_switch/switch_demo.py --check
uv run --frozen python labs/62_model_switch/switch_demo.py --replay --check
uv run --frozen pytest -q labs/62_model_switch
uv run --frozen ruff check labs/62_model_switch
uv run --frozen ruff format --check labs/62_model_switch
```

[제출한 함수](../../src/rule_replay/experiments/model_switch.py)는 실습과 API에서 공유한다. 준비 44개, 제공 검사 55개, 직접 작성 2개로 **101개**가 기본 CI에 포함된다. 고정 응답에서 모델 교체에 따른 최종 정답 증가와 손상은 모두 0건이다. [검증 결과](../../docs/verification.md#실습-62-재생-결과)와 가상 예제의 수치는 구분한다.

```bash
uv run --frozen python -m rule_replay.experiments.switch_report
```
