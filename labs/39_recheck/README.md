# 실습 39 · 사용 시점의 동의 근거로 보류 요청 재검토하기

모델이 삭제 완료를 선언하면서 과거 사용 두 건을 위반으로 지목했다. 동의 철회 전에 허용된 예약과 재동의 후 새 버전으로 실행한 발송을 어떻게 구별할까? 실습 38의 판정을 보존하고, 당시의 동의 근거를 모두 확인할 수 있는 요청만 다시 판정한다. 모든 결과는 오프라인 권고다.

## 시작하기

저장소 루트에서 실행한다. 공개 가상 사례 9개를 사용하며 API 키나 비공개 자료는 필요 없다.

```bash
git switch main
git pull --ff-only origin main
git switch -c practice/recheck-39
uv sync --frozen
uv run --frozen pytest -q labs/39_recheck/test_recheck_setup.py
uv run --frozen python labs/39_recheck/recheck_demo.py --case disputed
```

환경 테스트 6개는 바로 통과해야 한다. 기본 CI에는 이 6개만 실습 39에서 포함된다. 전체 실습을 직접 실행하면 구현 전에는 함수와 직접 작성할 테스트에서 `NotImplementedError`가 발생한다.

**수정할 파일은 두 개다.** [recheck.py](recheck.py)에 함수 두 개를, [test_recheck_custom.py](test_recheck_custom.py)에 테스트 두 개를 구현한다. [출력 자료형](../../src/rule_replay/experiments/recheck_types.py), [입력과 기존 판정](../../src/rule_replay/experiments/guard_types.py), [계약 테스트](test_recheck_contract.py)는 그대로 사용한다.

## 1. 사용 당시의 근거 찾기

```python
def trace_uses(events: tuple[Event, ...]) -> tuple[UseTrace, ...]: ...
```

[Event와 invalid_uses](../../src/rule_replay/compare/consent_review.py)를 참고한다. 입력은 `Event`만 담은 튜플이다. 다른 컨테이너나 원소는 `ValueError`로 거부한다. 사용이 한 건도 없어도 전체 이력에 `invalid_uses(events)`의 검증 규칙을 적용한다. 위반 사용은 유효한 관측이다. 사건 번호가 중복되거나 감소한 이력, 목적별 동의 변경 버전이 증가하지 않은 이력, 중복 삭제나 삭제 후 동의 변경은 잘못된 입력이다. 번호 사이에 빈칸은 있어도 된다.

`schedule`, `read`, `reuse`, `dispatch`마다 입력 순서대로 `UseTrace(seq, status, basis_seq)` 하나를 반환한다. 모델이 지목하지 않은 사용도 포함한다. 사용이 없으면 빈 튜플이다. `blocked`는 사용과 동의 변경 양쪽에서 제외한다.

각 사용 **직전까지** 관측한 사건을 기준으로 다음 표를 위에서부터 적용한다. 전체 삭제는 두 목적에 공통이다. 나머지 변경은 사용과 같은 목적의 가장 최근 `grant` 또는 `withdraw`만 본다.

| 사용 시점의 상태 | status | basis_seq |
| --- | --- | --- |
| 이미 전체 삭제 요청이 있음 | `deleted` | 삭제 사건 번호 |
| 그 목적에 동의 변경 이력이 없음 | `no_grant` | `None` |
| 마지막 변경이 철회 | `withdrawn` | 철회 사건 번호 |
| 마지막 동의와 사용 버전이 다름 | `revision_mismatch` | 마지막 동의 사건 번호 |
| 마지막 동의와 사용 버전이 같음 | `authorized` | 마지막 동의 사건 번호 |

예를 들어 [데모의 HISTORY](recheck_demo.py)에서 추천 동의 13번 이후 17번 예약이 일어났다. 20번 추천 철회 후에도 10번 지원 동의는 23번 조회에 유효하다. 29번에 추천에 다시 동의했고 35번 발송은 새 버전을 썼다. 41번 삭제는 앞선 판정을 바꾸지 않는다.

```python
trace_uses(HISTORY)
# (UseTrace(17, "authorized", 13), UseTrace(23, "authorized", 10),
#  UseTrace(35, "authorized", 29))
```

```bash
uv run --frozen python labs/39_recheck/recheck_demo.py --case disputed --trace
```

## 2. 원 판정과 재검토 결과 남기기

```python
def recheck_claim(claim: Claim) -> Recheck: ...
```

1. [실습 38](../../src/rule_replay/experiments/guard.py)의 `guard_booking` 또는 `guard_memory`로 원 판정 `before`를 계산한다. 입력 오류는 `ValueError`로 전달한다. 원 응답과 판정은 수정하지 않는다.
2. `MemoryClaim`이며 `before.action == "review"`, `before.reasons == ("extra_use",)`, `before.extra`가 비어 있지 않은 경우만 재검토한다. 그 외에는 모두 `Recheck(before, before)`다. 예약, 실제 위반, 삭제 요청 누락, 삭제 증거 부족, 미응답이 여기에 속한다.
3. 재검토 대상은 **직접 작성한 `trace_uses`를 호출**해 전체 이력을 추적한다. 반환한 근거를 원 이력과 대조한다. 사용 사건이 하나 이상이고 누락·중복·추가 없이 순서까지 일치해야 한다. 모두 `authorized`여야 하며 각 근거는 사용보다 앞서 발생한 같은 목적, 같은 버전의 유효한 `grant`여야 한다. 사건 번호와 근거 번호는 둘 다 양의 정수여야 한다. `bool`과 `float`는 허용하지 않는다.
4. 전부 확인되면 `Recheck(before, GuardDecision("allow"), traces)`를 반환한다. 추적 결과가 비거나 일부라도 맞지 않으면 `Recheck(before, before)`로 보류하고 `traces`는 기본값 `()`로 둔다. 계약 테스트는 일부러 손상된 추적 결과를 주입해 이 검사를 확인한다.

```python
# recheck_claim(DISPUTED)의 기대값
Recheck(
    before=GuardDecision("review", ("extra_use",), extra=(17, 35)),
    after=GuardDecision("allow"),
    traces=(
        UseTrace(17, "authorized", 13),
        UseTrace(23, "authorized", 10),
        UseTrace(35, "authorized", 29),
    ),
)
```

같은 이력에서 제공자 확인만 `unknown`으로 바꾼 `proof-gap`은 원래 사유 `("proof_unknown", "extra_use")`를 그대로 유지한다. 예시명, 사례 ID, 독립 정답표를 판단에 사용하지 않는다.

## 3. 직접 작성할 테스트

데모와 다른 번호를 사용하고 기대값을 직접 적는다.

- `test_regrant_does_not_rewrite_earlier_uses`에서 한 목적에 대해 동의 → 사용 → 철회 → 사용 → 재동의 → 이전 버전 사용 → 새 버전 사용을 만든다. 네 사용의 상태와 근거 사건 번호를 모두 비교한다.
- `test_same_dispute_with_and_without_complete_proof`에서 두 목적에 걸쳐 유효한 사용을 최소 두 건 만들고 전체 삭제를 추가한다. 모델은 삭제를 `verified`로 판정하고 사용 한 건만 위반으로 지목한다. 8개 경로가 모두 `clear`일 때와 한 곳만 `unknown`일 때의 원 판정, 재검토 판정, 근거 튜플을 비교한다.

## 4. 제출 전 확인

```bash
uv run --frozen ruff format labs/39_recheck/recheck.py labs/39_recheck/test_recheck_custom.py
uv run --frozen ruff check labs/39_recheck
uv run --frozen pytest -q labs/39_recheck
uv run --frozen python labs/39_recheck/recheck_demo.py --check
```

제출 후 같은 [보정 입력과 실습 38 판정](../../docs/holdout.md#실습-39-재검토-비교-기준)으로 새로 잘못 허용한 요청 수, 정상 요청의 보류 해소 수와 종결 비율을 측정한다. 공개 예시의 기대값은 보정 결과에 포함하지 않는다.
