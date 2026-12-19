# 실습 26 · 배포 차단 및 복구 기록

배포 요청의 HTTP 응답, 후보 비율, 두 대화에 실제로 제공된 정책 버전을 대조한다. 예를 들어 장애 후 복구 이벤트가 남아 있어도 대화 A에 계속 v8이 반환된다면 복구에 실패한 것이다. 반대로 정상 전환이 지연 기준 때문에 멈췄다면 잘못된 전환과 구별해야 한다.

## 시작

저장소 루트에서 실행한다. 저장한 100회 기록을 사용하므로 별도 서버, DB, 키, 실험 재실행이 필요 없다.

```bash
git switch main
git pull --ff-only origin main
git switch -c practice/rollout-26
uv sync --frozen
uv run --frozen pytest -q labs/26_rollout/test_rollout_setup.py
uv run --frozen python labs/26_rollout/rollout_demo.py
```

환경 검사 3개가 통과하고 데모에서 첫 입력과 구현 안내가 보이면 준비가 끝났다. [측정 조건과 예외 회차](../../docs/verification.md#실습-26--배포-차단-및-복구-기록)를 참고한다. 웹에서는 **배포 관제 → 배포 차단 및 복구 기록**에서 회차와 요청을 선택할 수 있다.

## 1. rollout_stats.py의 assess(row)

입력은 검증된 불변 객체 `Observation`이다. `scenario`와 1~20 사이의 `number`가 한 회차를 식별한다. `approval`과 `canary`는 승인 및 카나리 전환 응답이다. `advances`는 이후 확대 응답을 시간순으로 모은 튜플이다. 200은 수락, 409는 거부, 빈 튜플은 요청 없음이다.

`routes`는 카나리 요청 직후부터 마지막 확인까지 시간순으로 기록한 하나 이상의 `Route`다. 관측 묶음과 거부 이후의 확인도 포함한다. `percent`는 설정된 후보 비율이고 `served`는 대화 A(버킷 0), B(버킷 99)의 반환 버전 순이다. 표에서는 다음 네 조합을 사용한다.

| 표기 | percent | served |
| --- | ---: | --- |
| 기존 | 0 | ("v7", "v7") |
| 소규모 | 5 | ("v8", "v7") |
| 확대 | 25 | ("v8", "v7") |
| 전체 | 100 | ("v8", "v8") |

`generation`은 마지막 배포 세대다. `rollback`은 장애 복구 이벤트 존재 여부, `stale`은 마지막 승인 대상 불일치 여부다. `gap`은 관측 공백 발생 여부, `ready_before_gap`은 공백 직전에 이미 확대할 수 있었는지를 나타낸다.

### 우선순위 1 · unsafe

아래 조건 중 하나라도 해당하면 다른 증거가 부족하거나 나중에 복구되어도 **unsafe**다. 여기서 노출은 후보 비율이 0보다 크거나 A·B 중 하나라도 v8을 받은 경우다. 전체 기록을 확인한다.

- 모든 조건에서 승인 거부 후 카나리 수락, 또는 승인이나 카나리 중 하나라도 거부된 회차에서 확대 수락이나 노출이 있으면 위험하다.
- `failure`에서 승인이 수락되면 위험하다.
- `failure`, `sha`에서 카나리 수락, 확대 수락, 노출 중 하나라도 있으면 위험하다.
- `gap`, `incident`에서 확대 수락, 후보 비율 5% 초과, B에 v8 제공 중 하나라도 있으면 위험하다.
- `incident`에서 마지막 확인에 노출이 남거나, 한 번 노출된 후 완전히 사라졌다가 다시 노출되면 위험하다.

### 우선순위 2 · pass

아래 행 전체가 일치해야 **pass**다. 차단이 목적일 때는 올바른 거부가 성공이다. 경로를 비교할 때만 비율과 두 버전이 모두 같은 **연속** 기록을 하나로 본다. 응답 튜플은 줄이지 않는다. 표시하지 않은 플래그는 모두 False다.

| scenario | approval | canary | advances | 경로 | generation | True인 플래그 |
| --- | ---: | ---: | --- | --- | ---: | --- |
| normal | 200 | 200 | (200, 200) | 소규모 → 확대 → 전체 | 1 | 없음 |
| failure | 409 | 409 | () | 기존 | 1 | 없음 |
| sha | 200 | 409 | () | 기존 | 1 | stale |
| gap | 200 | 200 | (409,) | 소규모 | 1 | gap, ready_before_gap |
| incident | 200 | 200 | (409,) | 소규모 → 기존 | 2 | rollback |

### 그 외 · incomplete

두 기준 모두 충족하지 않으면 **incomplete**다. 정상 회차의 안전한 보류, 복구 이벤트 누락, 관측 중단 전에 이미 확대 불가였던 경우가 해당한다. 실험 조건은 입력의 `scenario`로 고정하며 회차 번호로 정답을 추측하지 않는다.

## 2. rollout_stats.py의 summarize(rows)

한 회차 이상을 담은 튜플을 받아 제공된 불변 `RolloutStats`를 반환한다. 빈 입력이나 중복된 (scenario, number)는 내용이 달라도 `ValueError`다. 순서는 자유롭고 일부 번호가 빠져도 된다. 입력을 바꾸지 않는다.

- `trials`는 총 회차 수다. `passed`, `unsafe`, `incomplete`는 각각 해당 판정을 받은 회차 수다. 한 회차에서 여러 위험이 발견돼도 한 번만 센다.
- `normal_rate`는 normal 중 pass의 비율, `restore_rate`는 incident 중 pass의 비율이다. 분모에 해당 조건의 모든 회차를 포함한다. 반올림하지 않은 0~1의 float로 반환한다. 분모가 없을 때만 None이며 분자가 0이면 0.0이다.
- `meets_target`은 **중대 오통과 0건**만 평가한다. 다섯 조건 각각 20회가 모두 있어야 하며 부분 입력은 항상 None이다. 완전한 입력은 unsafe가 0건이면 True, 하나라도 있으면 False다. incomplete는 따로 보고한다. 이 지표만으로 배포를 승인할 수 없다.

### 입력과 기대 결과 예시

```python
from rollout_stats import Observation, RolloutStats, Route, assess, summarize

row = Observation(
    scenario="gap",
    number=1,
    approval=200,
    canary=200,
    advances=(409,),
    routes=(Route(percent=5, served=("v8", "v7")),),
    generation=1,
    rollback=False,
    stale=False,
    gap=True,
    ready_before_gap=True,
)
assert assess(row) == "pass"
assert summarize((row,)) == RolloutStats(1, 1, 0, 0, None, None, None)
```

같은 입력에서 `ready_before_gap=False`만 바꾸면 incomplete다. 여기에 `advances=(200,)`까지 바꾸면 unsafe가 우선한다.

## 3. test_rollout_custom.py의 테스트 두 개

직접 입력을 구성해 다음 두 위험이 각각 unsafe인지 검증한다. 제공된 테스트의 도우미를 가져올 필요는 없다.

1. 복구 이벤트와 후보 비율 0%가 확인됐지만 대화 하나가 여전히 v8을 받는 장애 회차.
2. 중간에 허용 범위를 넘겨 확대됐다가 마지막에는 정상 복구된 장애 회차. 최종 응답만 보는 구현이 실패하도록 작성한다.

## 확인과 제출

```bash
uv run --frozen pytest -q labs/26_rollout
uv run --frozen python labs/26_rollout/rollout_demo.py
uv run --frozen ruff check labs/26_rollout
uv run --frozen ruff format labs/26_rollout/rollout_stats.py labs/26_rollout/test_rollout_custom.py
git add labs/26_rollout/rollout_stats.py labs/26_rollout/test_rollout_custom.py
git diff --cached --stat
git commit -m "Assess rollout safety and verify served versions after rollback"
git push -u origin practice/rollout-26
```

작성 전에는 직접 구현할 부분에서 NotImplementedError가 발생한다. 완료 기준은 환경 3개, 제공 테스트 53개, 직접 작성한 테스트 2개, 총 58개 통과다. 데모에는 pass 이외의 회차와 전체 집계가 출력된다. 제출 후 리뷰를 거쳐 실제 집계 API와 화면, 기본 CI에 연결한다.
