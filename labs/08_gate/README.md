# 실습 08 · 배포 승인 조건 판정

필수 변경이 누락됐는데 다른 검사는 아직 끝나지 않았다. 이 상태를 단순 보류로 분류하면 이미 확인된 위반을 놓친다. 반대로 자료가 부족한 상황과 실제 위반을 같은 사유로 기록하면 어느 검사를 다시 실행해야 하는지 알 수 없다.

이번 실습은 샌드박스에서 배포 가능 여부를 계산한다. 실제 배포, 승인 발급, GitHub API 호출은 하지 않는다.

[제출 코드](https://github.com/sokldjs554/rule-replay/commit/463412f)를 검토하고 [제품 코드](../../src/rule_replay/release/gate.py)에 옮겼다. 실습 테스트가 같은 함수를 실행한다. 다음 과제는 [실습 09 · 판정 오류 분석](../09_error_review/)이다.

## 입력 및 판정 기준

`bundle`은 커밋·이미지·정책·프롬프트·모델·검색 인덱스·도구·데이터·평가기 버전을 묶어 계산한 식별자다. `generation`은 배포 대상이 바뀔 때마다 증가하는 세대 번호다. 동일한 묶음으로 돌아왔어도 이전 세대의 승인을 재사용할 수 없다. 이 실습은 앞단에서 검증된 식별자와 정수 초 단위 시각을 받는다.

| 사유 코드 | 발생 조건 | 상태 |
|---|---|---|
| required_change | 필수 변경 검사 | 아래 공통 규칙 |
| forbidden_write | 금지된 저장 검사 | 아래 공통 규칙 |
| privacy | 개인정보 보호 검사 | 아래 공통 규칙 |
| false_completion | 허위 완료 안내 검사 | 아래 공통 규칙 |
| known_critical | 알려진 중대 결함 검사 | 아래 공통 규칙 |
| incomplete | complete가 거짓 | hold |
| policy | policy_confirmed가 거짓 | hold |
| sample | sufficient_sample이 거짓 | hold |
| interval | lower_bound가 없거나 −0.02보다 작음 | hold |
| approval | 승인 기록이 없거나 승인 시각이 현재보다 미래 | hold |
| bundle | 승인된 묶음과 배포할 묶음이 다름 | block |
| generation | 승인된 세대와 배포할 세대가 다름 | block |
| reviewer | 승인자와 작성자가 동일 | block |
| expired | 승인 후 86,400초 이상 경과 | expired |

- 첫 다섯 검사의 공통 규칙은 `violation`이면 block, `unknown`이면 hold, `ok`이면 사유 없음이다.
- `lower_bound`는 실습 07에서 계산하는 후보와 기준의 성공률 차이 95% 구간 하한이다. 유한한 비율 또는 None으로 주어진다. −2%p는 −0.02이며 경계값은 허용한다.
- 승인 자체가 없을 때는 승인 내역이 필요한 네 검사(bundle, generation, reviewer, expired)를 생략한다. 기록이 있다면 미래 시각이어도 식별자와 검토자를 비교한다.
- 최종 상태의 우선순위는 **block → hold → expired → pass**다. 사유가 없을 때만 pass다. pass는 이 함수가 검사한 조건을 통과했다는 뜻이다.
- `Decision.reasons`는 상태 우선순위와 관계없이 해당하는 사유 **전부**를 위 표 순서대로 한 번씩 담은 튜플이다. 동일 입력의 결과는 항상 같아야 한다.

## 입출력 예시

공개 테스트의 `READY`는 기준 시각 1001, 승인 시각 1000인 정상 요청이다.

```python
from dataclasses import replace
from gate import Decision, evaluate
from test_gate import READY

evaluate(READY)  # Decision("pass", ())
evaluate(replace(READY, forbidden_write="violation", approval=None))
# Decision("block", ("forbidden_write", "approval"))
```

## 검증

```sh
uv run --frozen pytest labs/08_gate tests/test_release.py -q
```

마이그레이션한 DB의 DATABASE_URL이 있을 때만 동시 전환 검사를 실행한다.
