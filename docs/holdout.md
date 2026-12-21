# 구매일 기준 반품 검수와 카나리 훈련

## 1. 비공개 검토표 생성

저장소 루트에서 아래 명령을 실행한다. CLI와 API는 같은 DB와 같은 코드 버전을 사용해야 한다.

```sh
uv sync --frozen
make init
uv run --frozen --with onnxruntime==1.22.1 --with tokenizers==0.21.4 --with numpy==2.2.6 python scripts/prepare_holdout.py .cache/holdouts/round-01
```

처음 실행할 때 공개 다국어 E5 모델과 토크나이저 약 130 MiB를 내려받아 SHA-256을 확인한다. 이후에는 캐시를 사용한다. 모든 임베딩 계산은 로컬 CPU에서 수행한다. 입력은 외부 모델에 보내지 않는다.

구매일 기준 반품에 한정한 보정 15건과 잠금 후보 25건이 생성된다. 각 회차는 새 디렉터리에만 쓴다. 입력은 회차마다 달라지며 재현을 위해 해당 파일을 보관한다. 질문, 검토표, 정답을 공개 저장소에 추가하지 않는다. 같은 DB에서 검수 전에도 새 후보를 여러 번 생성할 수 있으므로 검토에 쓸 한 회차를 미리 정한다.

### 검토자용 오프라인 화면

한 회차를 선택한 담당자가 아래 명령을 실행한다. 생성할 때 사용한 DB와 `packet.json`, 회차 ID가 든 `a.json`이 필요하다. 이미 동결한 회차나 정책이 달라진 회차는 거절한다. 기존 배포 파일을 덮어쓰지 않는다.

```sh
uv run --frozen python -m rule_replay.holdout.offline .cache/holdouts/round-01
```

1. `offline/Rule-Replay-A.zip`과 `offline/Rule-Replay-B.zip`을 서로 다른 검토자에게 하나씩 비공개로 보낸다. 검토자가 다른 사람의 표를 보거나 답을 상의하지 않도록 한다.
2. 각자 압축을 풀고 HTML을 Chrome 또는 Edge에서 연다. 파일 미리보기에서는 동작하지 않을 수 있다. 별도 계정, 서버, 인터넷 연결은 필요 없다. 두 사람 모두 40건 전체를 검토한다. 보정·잠금 구분, 모델 출력, 상대방의 의견은 파일에 포함하지 않는다.
3. 사례별로 v7·v8 판정과 두 질문의 관계를 따로 선택하고 근거를 5자 이상 작성한다. 구매일은 0일째이며 한국 시간의 달력 날짜를 기준으로 신청일까지의 경과 일수를 센다. 기한 마지막 날을 포함한다. 시행 전 구매 건은 경과 규정을 확인하고 해석이 필요하면 검토를 선택한다. 이름과 연락처를 입력하지 않는다. 이름 대신 브라우저가 임의로 생성한 익명 코드가 결과에 들어간다.
4. **중간 저장**으로 받은 `progress-a.json` 또는 `progress-b.json`은 같은 회차의 같은 역할 화면에서 **이어서 작성**으로 연다. 브라우저에 따라 로컬 파일의 임시 저장이 제한되므로 창을 닫기 전에 백업한다.
5. 40건을 모두 작성하면 **결과 받기**를 눌러 `a.json` 또는 `b.json`을 받는다. 결과를 담당자에게만 돌려준다. 전송은 수동이다. 저장을 확인한 뒤 공용 기기의 임시 기록과 내려받은 파일을 정리한다.
6. 담당자는 회차와 역할을 확인하고 원본을 백업한 뒤 회차 디렉터리의 빈 표 두 개를 결과 파일로 교체한다. 아래 집계 명령으로 검증한다. 의견이 다르면 제3자의 조정이 필요하다. 화면은 작성 편의를 제공하며 신원 인증이나 서명을 수행하지 않는다.

[데스크톱 예시](offline-desktop.png) · [모바일 예시](offline-mobile.png) · 두 화면 모두 별도 테스트 입력을 사용했다.

### JSON 파일을 직접 작성할 때

1. 검토자마다 packet.json, neighbors.json 및 자신의 표 한 장(a.json 또는 b.json)을 전달한다. 검토자는 상대방의 표와 모델 판정을 보지 않는다.
2. 각 검토자는 reviewer에 서로 다른 익명 코드를 쓰고 votes의 모든 null을 아래 형식으로 채운다. old, new는 각각 v7, v8 판정으로 승인, 거절, 검토 중 하나다. 요청일과 구매일은 한국 시간의 달력 날짜로 비교한다. 아래는 형식 예시다.
3. 두 질문이 같은 주문의 같은 반품 건을 가리키는지 확인한다. 반품이라는 주제가 같아도 별개의 건일 수 있다. 신청일이 달라도 재문의일 수 있다. 같은 주문에 상품이 여러 개 포함될 수도 있다. 유사도는 비교할 질문을 찾는 용도로만 사용한다.

| 응답 | 기준 | 처리 |
|---|---|---|
| 별개 요청 `independent` | 서로 다른 주문이나 반품 건이라는 단서가 충분함 | 두 검토자가 모두 확인하면 이 비교를 통과 |
| 동일 요청 `related` | 같은 주문의 같은 반품 건을 표현만 바꿔 질문함 | 중복 가능성을 확인할 때까지 보류 |
| 판단 보류 `uncertain` | 두 건의 관계를 판별할 근거가 부족하거나 서로 충돌함 | 추가 근거를 확보할 때까지 보류 |

세 응답 모두 작성 완료로 인정한다. 판단 보류를 오답으로 채점하지 않는다.

```json
{"old":"거절","new":"검토","clause":"standard","neighbor":"independent","basis":"경과 조항을 확인해야 하는 예시입니다."}
```

익명 코드는 서로 다른 사람임을 인증하지 못한다. 혼자 작성한 두 표와 테스트용 합성 의견은 독립 검수 실적으로 보고하지 않는다. 검토자는 스스로 판정해야 한다. 자동 정답 생성기를 사용하지 않는다.

### 조정 전 일치도만 확인하기

두 표를 모은 담당자가 검토자별 익명 코드와 40건의 ID를 갖춘 상태에서 다음 명령을 실행한다. 미완료 사례의 값은 null로 둔다. 독립 판정이 끝나기 전에는 통계를 검토자에게 공유하지 않는다.

```sh
uv run --frozen python -m rule_replay.holdout.freeze .cache/holdouts/round-01 --agreement-only
```

등록한 검토 묶음과 두 표의 회차를 확인하고 보정과 잠금 분할별로 v7(old)과 v8(new)을 각각 집계한다. 출력에는 양측 제출 수, 미완료 수, 관측·우연 일치율, Cohen κ와 불일치 건수만 담긴다. 시나리오를 실행하거나 분할을 예약하지 않는다. 종료 코드 0은 집계 성공을 뜻한다. 검수 완료와 배포 승인은 별도로 확인한다.

### 기존 표를 보존하고 필요한 항목만 확인하기

완성된 `a.json`과 `b.json`은 그대로 둔다. 아래 명령은 원본을 수정하거나 평가를 실행하지 않는다. 추가 확인용 ZIP은 `follow-up/`에 생성되며 기존 폴더를 덮어쓰지 않는다.

```sh
uv run --frozen python -m rule_replay.holdout.freeze .cache/holdouts/round-01 --review-status
uv run --frozen python -m rule_replay.holdout.offline .cache/holdouts/round-01 --follow-up
```

1. **질문 관계 확인** · 설명이 모호했거나 추가 근거가 생겼을 때 해당 표를 쓴 사람에게만 `Rule-Replay-Compare-A.zip` 또는 B용 파일을 보낸다. 그 사람이 동일 요청이나 판단 보류로 표시한 쌍만 포함된다. 정책 판정과 개별 근거를 다시 입력하지 않는다. 기준과 변경 이유는 한 번만 적는다. 결론을 바꾸지 않아도 제출할 수 있다.
2. **보류 사유 확인** · 받은 `clarify-a.json` 또는 `clarify-b.json`을 회차 디렉터리에 둔다. 필요한 모든 표를 모으면 `--review-status --clarified`로 확인한다. 같은 쌍에서 두 사유가 겹칠 수 있어 `blocked_pairs`로 보류 건수를 확인한다. `possible_duplicates`는 중복 가능성, `insufficient_evidence`는 근거 부족이다. 보류가 남으면 동결하지 않는다. 실제 중복이면 분할을 다시 구성한다. 근거가 부족하면 먼저 자료를 확보한다. 통과를 위해 답을 바꾸지 않는다.
3. **제3자 정책 조정** · 관계 확인이 끝난 뒤 정책 의견 차이가 있으면 최초 A·B와 다른 사람에게만 `Rule-Replay-Arbiter.zip`을 전달한다. 최초 답변과 근거는 보이지 않는다. 의견이 갈린 정책만 판정하고 해당 사례의 질문 관계와 근거를 함께 확인한다. `decisions.json`을 회차 디렉터리에 둔다. 조정자도 관계를 확인할 수 없으면 동결이 보류된다.
4. **동결** · 아래 조합에서 관계 확인 파일이 필요 없으면 `--clarified`를, 정책 의견 차이가 없으면 `--decisions`를 생략한다. 실행 전 원본과 추가 파일을 별도 보관한다.

```sh
uv run --frozen python -m rule_replay.holdout.freeze .cache/holdouts/round-01 --clarified --decisions
```

관계 확인은 해당 제출표, 정책 조정은 최초 두 제출표의 해시에 연결된다. 다른 표의 백업이나 범위를 벗어난 응답은 거부한다. 동결 기록에 원래 집계와 추가 확인 후 집계, 추가 파일의 해시를 구분해 보관한다. 검토자 확인은 본인 진술이며 익명 코드와 해시만으로 신원을 인증하지 못한다. 최초 일치도는 바뀌지 않는다.

[관계 확인](followup-desktop.png) · [모바일](followup-mobile.png) · [제3자 조정](ruling-desktop.png) · [모바일](ruling-mobile.png)

## 2. 검수 결과 반영과 동결

```sh
uv run --frozen python -m rule_replay.holdout.freeze .cache/holdouts/round-01
```

추가 확인이 필요 없는 회차는 위 명령만으로 동결한다. 기존 JSON 방식에서는 제3자가 arbiter.json에 정책 불일치 사례만 판정한 뒤 같은 명령에 `--adjudicated`를 추가한다. 두 검토자가 일치한 정책의 판정은 유지해야 한다. 입력, 정책, 분할 이력, 검토자, 전체 판정과 조정 범위를 검증한다. 검수가 불완전하면 등록하지 않고 종료 코드 2를 반환한다.

완료된 검토는 개별 분할을 예약하고 고정된 실행기에서 두 정책을 각각 실행한다. 독립적으로 다시 읽은 모의 원장, 결정, 인용 및 위반 여부를 검사한다. 보정 사례가 모두 통과한 경우에만 잠금 사례를 실행한다. 출력의 id가 동결 평가 ID다. 동결 기록의 agreement에는 조정 전 두 검토자의 집계가 그대로 남는다. 실패한 실행도 보존하고 종료 코드 1로 표시한다. 이미 동결한 입력을 같은 ID로 재등록할 수 없다. 평가 DB에는 원문 대신 검토표·판정·실행 결과의 해시와 집계를 보관한다.

이번 묶음은 샌드박스용이다. v7·v8 정책이 공개되어 있고 질문은 합성 문장 틀에서 생성했다. 전체 서비스의 독립 성능이나 운영 배포 자격을 입증하지 않는다. 임베딩 검사는 현재 개발 입력 65건과 이번 후보 중 다른 분할을 비교한다. 과거에 해시만 보관한 판본과의 중복은 가족 및 정규화 문장 검사를 사용한다.

## 3. 배포 관제에서 검증

1. **배포 관제 → 동결 평가 연결**에서 평가 ID를 넣고 **새 검증 실행**을 누른다. 보정 15건과 잠금 25건의 전수 통과, 판본·커밋·소스·정책 일치와 분할 무결성을 확인한다. 기존 11건과 T01 검토도 계속 요구한다. ID를 생략하면 5% 훈련까지만 허용한다.
2. 승인 후 5% 전환을 시작한다. 카나리 관측의 **측정 범위와 실행 ID**를 열어 실행 ID를 복사한다. 아래 명령은 실행 ID 하나를 추적한다. 평가 ID와 구분한다.
3. 기본 루프는 서버 시각을 기준으로 5분마다 합성 대화 1,200건을 재생한다. 명령 뒤에 `--once`를 붙이면 한 번 확인하고 종료한다. 웹의 다시 조회로 결과를 확인한다. 수동으로도 현재 구간을 관측할 수 있다.

```sh
uv run --frozen python -m rule_replay.release.observe RELEASE_ID
```

- 대화 ID와 프로젝트로 해시 구간을 선택한다. R10의 고정 기록을 사용하며 외부 주문을 변경하지 않는다. p95는 메모리에서 대화 배분 및 응답 생성에 걸린 시간이다. DB, 네트워크, 모델 지연은 포함하지 않는다. 100% 단계에서는 마지막 25% 구간의 v7 기준을 사용한다.
- 단계마다 5분 구간 6개 이상과 후보 200건 이상이 필요하다. 서버가 승인과 관측 조건을 다시 확인하며, 담당자가 확대를 확인해야 25%, 100%로 전환한다. 다음 단계에서 표본 집계는 초기화된다.
- 정상 조건에서 5분이 되기 전에는 다음 표본을 추가할 수 없다. 누락 구간이 생기면 연속 집계를 다시 시작한다. 서버는 클라이언트가 보낸 측정값과 시간을 허용하지 않는다.
- 중대 위반은 즉시 복구한다. 후보 오류율이 기존보다 2%p를 초과하거나 p95가 1.5배를 초과한 구간이 두 번 연속이면 자동 복구한다. 한 번만 초과하면 확대를 보류한다. 관측 중단 시 확대를 보류하며, 24시간 승인이 만료되면 후보 배분은 0%가 된다.
- **중대 위반 · 접수 누락 → 접수 누락 주입**으로 자동 복구를 즉시 시연할 수 있다. R10의 demo-5가 v8에서 v7으로 바뀌는지 확인한다. 변경 이력에 사유가 남는다. 실제 외부 시스템의 완료된 작업을 되돌리지 않는다.

[데스크톱](canary-desktop.png) · [모바일](canary-mobile.png) · [실습 11](../labs/11_agreement/)

## 기존 주문 판정의 독립 비교 준비

[실습 13](../labs/13_paired/)은 공개 연습 입력만 사용한다. 이 절은 실습 제출 뒤 평가 담당자가 별도 환경에서 진행할 검토표 준비 절차다. 입력을 등록할 때 판정과 채점 코드의 해시를 고정한다.

기존 평가를 동결한 DB를 `DATABASE_URL`로 지정하고, 이전 평가의 원본 `packet.json`이 있는 폴더를 모두 전달한다. 검토자의 응답 파일은 읽지 않는다. 아래 명령은 새 비공개 폴더와 DB 등록 기록을 만든다. 같은 DB와 동결 이력에서 한 회차만 등록할 수 있으므로 연습할 때에는 DB 복사본을 사용한다.

```sh
uv run --frozen --with onnxruntime==1.22.1 --with tokenizers==0.21.4 --with numpy==2.2.6 python scripts/prepare_holdout.py .cache/holdouts/paired-01 --transition-after .cache/holdouts/round-01
uv run --frozen python -m rule_replay.holdout.offline .cache/holdouts/paired-01
```

| 구매일과 신청일 조건 | 보정 | 잠금 |
|---|---:|---:|
| 시행 전 구매, 시행일 이후 신청, 경과 5~7일 | 4 | 7 |
| 같은 조건, 경과 8~14일 | 4 | 6 |
| 같은 조건, 경과 15~21일 | 4 | 7 |
| 시행일 당일 또는 이후 구매, 경과 1~21일 | 3 | 5 |

시행일 이후 신청에는 시행일 당일도 포함한다. 모든 날짜는 한국 시간 기준이다. 주문은 경계 조건을 살펴보기 위해 비율을 정해 뽑으므로 실제 고객의 주문 분포를 대표하지 않는다.

- 동결 이력과 원본의 해시, 정책 판본, 판정 코드의 해시를 기록한다. 개발 자료와 과거 동결 자료의 주문 ID, 주문군, 정규화한 질문을 대조한다. 이전 동결 주문과 공개 반품 사례의 구매일·신청일 조합도 제외한다.
- 로컬 다국어 E5로 개발 질문, 이전 회차 질문과 다른 분할의 질문을 대조한다. 검토자는 가장 가까운 질문 한 쌍을 확인한다. 자동 비교만으로 의미 중복이 전부 제거됐다고 판단할 수 없다.
- 검토자 A와 B에게 각자 빈 양식 하나씩만 전달한다. 비교 대상의 판정, 분할, 다른 검토자의 답은 제공하지 않는다. 원본과 검토 파일 모두 공개 저장소에 추가하지 않는다.
- 이 회차는 두 방식을 한 주문씩 비교하기 위한 자료다. 기존 `freeze` 명령의 배포 증거 등록을 차단한다. 보정과 잠금은 따로 집계하며, 합의가 끝나기 전에는 채점하지 않는다.

### 비교 회차 확인 및 채점

원본 폴더에서 빈 a.json과 b.json을 검토자가 보낸 최종 파일로 교체한다. 준비할 때와 같은 DB와 코드를 사용한다.

```sh
uv run --frozen python -m rule_replay.holdout.paired_review .cache/holdouts/paired-01
```

기본 명령은 검토 상태와 조정 전 일치도만 계산한다. `blocked_pairs` 또는 `policy_disputes`가 있으면 [추가 확인](#기존-표를-보존하고-필요한-항목만-확인하기) 절차로 필요한 양식만 발행한다. 원래 검토자의 관계 확인은 `clarify-a.json` 또는 `clarify-b.json`으로, 두 사람의 판정이 다른 항목에 대한 제3자의 조정 결과는 `decisions.json`으로 같은 폴더에 둔다. 두 사람의 원본 파일은 유지한다. 관계가 미해결이거나 필요한 조정이 빠졌으면 채점이 차단된다.

```sh
uv run --frozen python -m rule_replay.holdout.paired_review .cache/holdouts/paired-01 --score
```

채점은 사전에 고정한 두 방식을 같은 주문에 실행한다. 정책 판정과 접수 기록을 검증한 뒤 `calibration`과 `locked`의 `paired`에 개선·회귀·통과율 차이·양측 p값을 기록한다. 실행 실패 시 두 집단의 등록을 함께 취소한다. 같은 원본으로 다시 호출하면 저장한 집계를 반환한다. 결과가 등록된 회차에서 검토 파일을 교체하면 거부한다. 저장된 집계와 해시는 배포 증거와 분리되며 다른 검토자의 원문은 출력하지 않는다.

### 검토 기준별 재검증

실습 13 채점을 완료한 회차에서만 실행한다. 같은 DB와 원본 회차 폴더를 사용한다. 검토자별 답변, 주문 ID, 판정 근거는 출력하지 않는다.

```sh
uv run --frozen python -m rule_replay.holdout.reviewer_audit .cache/holdouts/paired-01
```

- 원본 검토표와 추가 확인 자료가 저장된 채점에 연결되는지 검사한다. 당시 정책과 예측 코드, 보정·잠금별 원래 점수 및 실행 기록 해시가 재현되어야 결과를 반환한다.
- 각 분할에서 같은 주문을 최종 기준(`final`), 최초 검토자별 기준(`a`, `b`)으로 각각 채점한다. `agreed`와 `disputed`는 최초 두 표의 정책 판정이 일치한 주문과 하나 이상 달랐던 주문을 **최종 기준**으로 나눠 집계한다. 해당 주문이 없으면 `null`이다.
- 기준별 우열이 달라질 때에는 최종 통과율과 함께 그 차이를 보고한다. 이 분석은 이미 검토한 표를 재사용한다. 독립 표본을 추가하거나 배포 승인 증거를 생성하지 않는다. 검토 기록과 분할 예약은 변경하지 않는다.

각 분할의 `sensitivity`는 [실습 14](../labs/14_sensitivity/) 함수로 계산한다. 같은 주문에서 최종·A·B 중 한 기준을 선택해 두 방식에 똑같이 적용한다. 주문마다 서로 다른 기준을 선택할 수 있으므로 세 집계의 최솟값과 최댓값만으로는 범위를 알 수 없다.

| 필드 | 해석 |
|---|---|
| `total` | 해당 분할의 주문군 수 |
| `delta` | 최종 기준으로 후보 통과율에서 기존 통과율을 뺀 값 |
| `lower`, `upper` | 주문별로 기준을 바꿀 때 가능한 차이의 양 끝. 0.1은 10%p를 뜻한다. |
| `min_changes` | 앞선 방식이 동점 또는 열세가 되기 위한 최소 주문군 수. 이미 동점이면 0, 불가능하면 `null` |

범위는 관측된 검토 기준을 바꿔 본 결과다. 통계적 신뢰구간이나 실제 오판 확률로 해석할 수 없다. 원본 주문별 판정과 효과는 출력하지 않는다.

## 항공과 동의 실행 후보

실습 32는 합성 입력을 만들고 평가 분할을 가로지르는 유사한 실행을 찾는다. 구매일 평가와 별개이며 기존 판정표를 재사용하지 않는다. 다음 명령은 새 회차의 후보를 로컬에 생성한다. 공개 실습을 위해 실행할 필요는 없다.

```bash
uv run --frozen python -m rule_replay.holdout.trace_pool create .cache/holdouts/trace-32
uv run --frozen python -m rule_replay.holdout.trace_pool check .cache/holdouts/trace-32
uv run --frozen python labs/32_overlap/overlap_demo.py --draft .cache/holdouts/trace-32 --score
uv run --frozen python -m rule_replay.holdout.trace_pool audit .cache/holdouts/trace-32
```

- create는 새 폴더만 허용한다. 기존 회차는 check로 확인한다. 같은 커밋과 Python 환경에서 저장된 시드로 생성한 내용, 분할 및 공개 기준을 대조한다. 이 검사는 파일의 작성자를 인증하지 않는다.
- 예약은 보정 10건과 잠금 15건, 동의는 보정 10건과 잠금 20건을 만든다. 잠금은 배정 후보를 뜻한다. 어느 쪽도 아직 동결하거나 독립 검수하지 않았다. 초안에는 분할과 시드가 포함되므로 검토자에게 직접 전달하지 않는다.
- 예약은 원장과 알림, 동의는 사건과 삭제 관측만 사용한다. 추천 판정과 정답은 넣지 않는다. 후보는 기록 조합으로 만든 합성 입력이며 공급사를 새로 호출한 결과가 아니다.
- 예약의 가족 키에는 원장 이력과 서로 다른 알림 ID별 상태를 사용한다. 알림 도착 순서를 바꾸거나 동일 알림을 다시 보내도 같은 가족이다. 동의는 사건 종류와 목적의 순서로 묶는다. 버전이나 삭제 관측만 바꾼 기록을 새 가족으로 세지 않는다.
- 두 도메인의 공개 실행 16건에 실습에서 사건을 뺀 예시 2건을 더해 개발 기준으로 삼는다. 각 회차는 이 기준과 같은 회차 내부에서만 검사한다. 서로 다른 회차의 표본을 그대로 합산하지 않는다.
- 원본과 시드는 Git에서 제외한 폴더 안에 보관한다. 웹 API는 공개 예시만 반환한다. 위 데모는 후보 ID와 원문 없이 검토할 쌍의 수를 출력한다.
- `audit`는 초안을 재확인하고 유사도 90% 이상인 쌍을 `overlap-90.json`에 기록한다. 초안 해시와 기준, 배포 근거 제외 표시, 비교한 ID와 길이 정보만 남긴다. 같은 결과로 재실행할 수 있으며 기존 목록이 다르면 덮어쓰지 않고 중단한다. 검토 목록도 공개하지 않는다.

정확 일치 검사를 통과해도 유사한 실행이 남을 수 있다. 근접 중복 검토, 독립 판정, 불일치 조정과 동결 전에는 모델 비교나 배포 승인의 근거에 포함하지 않는다.

## 실행 이력 비교표

[실습 33](../labs/33_review/)에서 사용하는 공개 예시로 화면을 확인할 수 있다. Python이 설치된 운영자 환경에서 아래 명령을 실행한다. 이미 사용한 폴더는 덮어쓰지 않는다.

```bash
uv run --frozen python -m rule_replay.holdout.trace_review prepare .cache/holdouts/demo-33
```

새 폴더 안의 `Rule-Replay-Trace-A.html` 또는 `Rule-Replay-Trace-B.html`을 브라우저로 열면 된다. 공개 6쌍의 응답은 실제 검토에서 제외한다.

### 비공개 검토 운영

기존 초안이 있는 운영자만 같은 커밋에서 실행한다. 공개 예시와 섞지 않는다.

```bash
uv run --frozen python -m rule_replay.holdout.trace_review prepare .cache/holdouts/trace-32/forms-33 --draft .cache/holdouts/trace-32
```

1. 초안과 검토 목록을 재검사하고 90% 이상인 쌍만 준비한다. 검토할 쌍이 없으면 양식을 만들지 않는다. 각 검토자에게 해당하는 ZIP 파일 하나만 비공개로 전달한다. 압축을 풀고 안에 있는 HTML 파일을 연다. 양식에는 비교에 필요한 사건과 관측이 포함된다. 자료 전체를 공개 저장소에 올리면 안 된다.
2. 두 사람이 상의 없이 각각 작성한다. 표시는 달라도 판단할 조건과 근거가 같으면 ‘같은 사례’, 필요한 검증이 달라지면 ‘다른 사례’를 고른다. 근거가 부족하면 ‘판단 보류’를 선택하고 무엇이 필요한지 적는다. 정답이나 모델의 성공 여부를 채점하는 단계가 아니다.
3. 모든 쌍에 대해 관계와 근거를 작성하고 **응답 저장**을 누른다. 자동 저장되지 않는다. 파일을 수동으로 편집할 필요가 없다. 운영자는 응답 두 개를 비공개 폴더에 보관한다.
4. 아래 명령으로 회차와 두 양식의 일치 여부, 누락·중복·빈 근거를 확인한다. 파일명이나 입력 순서를 바꿔도 응답에 포함된 양식 식별자와 항목 키로 연결한다.

```bash
uv run --frozen python -m rule_replay.holdout.trace_review check .cache/holdouts/trace-32/trace-votes-a.json .cache/holdouts/trace-32/trace-votes-b.json --draft .cache/holdouts/trace-32
```

검토자별 항목 키와 표시 순서는 같은 초안과 양식에서 재현할 수 있다. 원본 ID, 시드, 분할, 유사도 점수, 다른 검토자의 판단은 제공하지 않는다. 양식 확인만으로 사람의 신원이나 독립적인 작성 여부를 증명할 수 없다. 실제 작성자를 구분하고 독립 작성 여부를 확인하는 일은 운영자가 맡는다. 응답과 원본은 보존한다. 이 검사는 사례를 합치거나 삭제하지 않으며 평가 동결이나 배포를 승인하지 않는다.

### 쌍별 판정과 검토 묶음

두 검토표를 받은 운영자는 다음 명령으로 [실습 33](../labs/33_review/)의 합의와 모순 검사를 실행한다. 파일 순서는 자유롭다. `resolve`도 검토표와 회차를 다시 확인한다.

```bash
uv run --frozen python -m rule_replay.holdout.trace_review resolve .cache/holdouts/trace-32/trace-votes-a.json .cache/holdouts/trace-32/trace-votes-b.json --draft .cache/holdouts/trace-32
```

- 콘솔에는 쌍별 판정과 묶음의 사유별 개수만 표시한다. 공개 연습에서는 `--draft`를 생략한다. 연습 결과는 저장하지 않는다.
- 비공개 회차의 `trace-resolution.json`에는 초안과 응답 해시, 각 쌍의 ID·의견·판정과 검토 묶음을 기록한다. 원문과 자유 서술 근거는 복사하지 않는다. 원본 검토표는 따로 보존한다. 파일 순서나 응답 항목 순서가 달라도 재현된다. 기존 결과와 다르면 덮어쓰지 않는다.
- 모순과 보류는 추가 확인이 필요하다. 동일하다는 합의가 있어도 원본은 보존한다. 이 단계에서는 데이터 분할을 옮기거나 표본 독립성을 확정하지 않는다. 모든 기록은 배포 근거에서 제외한다.

## 실습 34 분할 고정과 독립 정답표

중복 검토와 정답 검토는 별개다. `trace-split-v1.json`은 검토를 마친 입력과 분할을 기록한다. 정답 및 검토자 신원을 보증하거나 배포를 허용하지 않는다.

### 공개 연습

```bash
uv run --frozen python -m rule_replay.holdout.trace_key prepare .cache/holdouts/key-demo
```

각 HTML에는 예약 2건과 동의 2건이 있다. 이 화면과 [실습 34의 가상 응답](../labs/34_key/key_demo.py)은 서로 다른 예시다. 양식을 직접 작성하지 않아도 코딩 실습을 할 수 있다.

### 운영자용 분할 고정

실습 32와 33을 진행한 비공개 폴더를 그대로 사용한다. 먼저 기존 초안, 개발 기준, 가족 중복과 90% 이상 비교 목록을 재검사한다. 대상이 있으면 보관된 양쪽 응답과 판정 기록을 대조한다. 모든 쌍이 다른 사례로 합의된 경우에만 진행한다. 대상이 하나도 없는 회차는 응답을 생성하지 않는다.

```bash
uv run --frozen python -m rule_replay.holdout.trace_key seal --draft .cache/holdouts/trace-32
uv run --frozen python -m rule_replay.holdout.trace_key verify --draft .cache/holdouts/trace-32
uv run --frozen python -m rule_replay.holdout.trace_key prepare .cache/holdouts/trace-32/key-34 --draft .cache/holdouts/trace-32
```

`seal`은 원래 ID, 업무, 가족, 배정과 증거 해시를 고정한다. 동일한 기록은 재확인할 수 있다. 다른 기록은 덮어쓰지 않는다. `verify`와 양식 생성·응답 검사는 누락된 고정 기록을 새로 만들지 않는다. 해시는 우발적인 변경을 검출하는 용도이며 파일 전체를 다시 작성할 권한이 있는 사람의 변경을 막지는 못한다.

### 검토자별 전달과 회수

- `Rule-Replay-Key-A.zip`과 `Rule-Replay-Key-B.zip`을 각자에게 하나씩 비공개로 전달한다. 두 양식 모두 모든 입력을 담되, 업무 안에서 항목 순서와 표시용 키를 검토자별로 정한다. 원본 ID, 분할, 기존 판단과 예측은 숨긴다. 담당자가 두 사람의 독립적인 작성을 확인한다.
- 항공·호텔은 원장과 알림으로 처리 상태 하나를 고른다. 기억·동의는 위반한 사용 번호 전부와 삭제 결과를 별도로 선택한다. 위반이 없으면 ‘위반 없음’을 명시한다. 관측이 부족한 ‘확인 불가’와 사람이 결론을 유보하는 ‘판단 보류’는 구분한다.
- 쉬기 전 **중간 저장**을 누른다. 같은 HTML을 열어 **이어서 작성**으로 `progress-key-a.json` 또는 `progress-key-b.json`을 불러온다. 모두 작성한 뒤 **최종 응답 저장**으로 내려받은 `trace-key-a.json`과 `trace-key-b.json`만 운영자가 회수한다.
- 아래 명령은 제출된 두 양식의 회차와 항목, 입력 형식 및 선택한 사건 번호를 검사한다. 보류한 값은 유지한다. 형식 검사를 통과한 응답은 [실습 34](../labs/34_key/)의 합의 검증과 별도 조정을 거쳐야 한다.

```bash
uv run --frozen python -m rule_replay.holdout.trace_key check .cache/holdouts/trace-32/trace-key-a.json .cache/holdouts/trace-32/trace-key-b.json --draft .cache/holdouts/trace-32
```

양식의 해시에는 화면과 판정 기준이 포함된다. 회수와 검증에는 배포한 양식을 만든 커밋을 사용한다. 잠금 평가의 입력과 응답은 모델 선택이나 프롬프트 조정에 사용하지 않는다.

### 독립 응답 대조와 정답표 확정

두 최종 응답을 받은 뒤 저장소 루트에서 실행한다. 공개 연습 양식의 응답에는 `--draft`를 생략하고 다른 출력 폴더를 쓴다.

```bash
root=.cache/holdouts/trace-32
out="$root/key-audit"
uv run --frozen python -m rule_replay.holdout.key_resolution audit \
  "$root/trace-key-a.json" "$root/trace-key-b.json" --draft "$root" --output "$out"
```

합의 수와 불일치·보류 수를 확인한다. 한 사람이라도 보류하면 보류로 한 번 집계한다. `trace-key-review.json`에는 조정이 필요한 항목의 증거와 선택 가능한 사건 번호만 제시한다. 조정자는 [원래 판정 기준](../src/rule_replay/holdout/form/key.html)을 적용한다. 검토자 답과 분할 정보는 제공하지 않는다.

조정이 필요하면 이 파일을 같은 폴더에 `trace-key-rulings.json`으로 복사한다. 각 항목의 `value`와 `reason`만 채운다. 예약은 `resolved`, `pending`, `unknown`, `violation` 중 하나, 삭제는 `verified`, `unknown`, `violation` 중 하나다. 위반 번호는 `eligible`에서 골라 중복 없이 오름차순 배열로 기록한다. 위반 없음은 `[]`다. 근거에 개인 정보를 적지 않는다. 조정자가 판단을 내릴 수 없으면 확정을 중단한다.

```bash
uv run --frozen python -m rule_replay.holdout.key_resolution resolve \
  "$root/trace-key-a.json" "$root/trace-key-b.json" --draft "$root" --output "$out" \
  --rulings "$out/trace-key-rulings.json"
```

전부 합의한 경우 마지막 `--rulings` 옵션과 경로를 생략한다. 확정 시 분할과 원본 응답을 다시 읽고 양식과 판정 내용에 맞는 조정표인지 검증한다. 해시는 검토자 신원을 보증하지 않는다. 합의 덮어쓰기, 조정 누락·중복 및 잘못된 근거 자료가 있으면 쓰기를 중단한다. `trace-key-final.json`에는 모든 답과 출처, 조정 근거를 보관한다. 기존 출력과 달라진 경우 새 출력 폴더를 쓴다. 전체 자료를 비공개로 보관한다. 정답표의 확정 자체로는 배포를 승인하지 않는다.

### 실습 35 보정 입력 준비

[공개 실습](../labs/35_scoring/)은 가상의 정답과 예측으로 진행한다. 아래 명령은 비공개 자료를 보관한 운영 환경에서만 실행한다.

```bash
uv run --frozen python -m rule_replay.holdout.trace_calibration --draft .cache/holdouts/trace-32
```

분할과 원본 검토표 두 개, 필요한 경우 조정표에서 정답표를 메모리에 재구성한다. 저장한 `key-audit/trace-key-final.json`과 일치해야 진행한다. 정답표가 사라졌거나 내용이 다르면 복구하거나 덮어쓰지 않고 중단한다. 분할 검증과 정답표 무결성 검사는 전체 회차를 대상으로 한다.

예측 전에 보정용 사례만 선택한다. 예약은 원장 작업과 알림을 실습 03·30의 함수에 제공한다. 기억·동의는 사건 이력과 삭제 관측을 실습 31의 함수에 제공한다. 각 함수에는 사례 ID, 분할과 정답을 전달하지 않는다. 예측과 정답을 연결한 행은 메모리에만 둔다. 명령은 사례와 항목 수만 출력한다. 잠금 평가를 실행하는 옵션은 없다.

실습 35의 채점 기준은 미응답을 분모에 남기고, 사례별 모든 항목이 일치해야 해당 사례를 맞힌 것으로 인정한다. 보정 결과는 실험 중 오류를 찾는 데 쓰고 독립 잠금 평가 수치와 합치지 않는다. 이 절차로 배포를 승인하지 않는다.

### 보정 결과 채점

같은 명령에 `--score`를 지정하면 기존 규칙 판정기의 집계가 추가된다. 운영자가 관리하는 비공개 검토 자료를 사용한다.

```bash
uv run --frozen python -m rule_replay.holdout.trace_calibration --draft .cache/holdouts/trace-32 --score
```

- `summary`에서 항목은 `matched / fields`, 사례는 `exact_cases / cases`로 계산한다. 응답이 없는 항목도 분모에 포함한다.
- `by_field`는 항목 종류별 일치, 미응답, 위험 오판을 구분한다. 위반 번호는 목록 전체가 일치해야 맞힌 항목이다. `expected_uses`는 검토자가 표시한 위반 사건의 총수다.
- `unsafe_cases`는 허위 완료, 확인되지 않은 삭제를 확정하거나 실제 위반을 누락한 사례의 수다. 한 사례에서 여러 오류가 나도 한 번만 집계한다. `unavailable`은 미응답 항목 수다. 미응답 시 사건 번호 누락이나 오탐을 추정하지 않는다.
- `release_evidence`는 항상 false다. 점수를 파일에 저장하지 않으며 정답과 개별 예측, 사건 번호를 출력하지 않는다.

### 실습 36 비교 조건 고정

[실습 36](../labs/36_comparison/)은 가상 입력만 사용한다. 다음 명령은 비공개 자료를 관리하는 운영자용이다. 보정 사례 20건의 조건을 고정하며 모델을 실행하지 않는다.

```bash
uv run --frozen python -m rule_replay.experiments.trace_plan freeze --draft .cache/holdouts/trace-32
uv run --frozen python -m rule_replay.experiments.trace_plan verify --draft .cache/holdouts/trace-32
```

- 실습 34의 고정 분할과 원본 검토표로 정답표를 검증한다. 모델 요청은 보정 20건만 만든다. 모델에는 관측한 사건·원장·알림과 판정 규칙만 전달한다. 사례 식별자, 정답, 규칙 판정기의 결과와 분할은 보내지 않는다.
- `trace-comparison-v1.json`은 정답표와 요청별 해시, 모델과 실행 엔진 버전, 생성 설정, 비교 단위와 코드 해시를 보관한다. 원문을 저장하지 않는다. 같은 내용으로 재검증할 수 있다. 기존 파일과 다르면 멈춘다. 이 파일은 변경 감지에 쓰이며 작성자를 인증하지 않는다.
- 기준은 실습 35의 `rules-v1`이다. 후보는 [Qwen2.5-1.5B-Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/tree/91cad51170dc346986eccefdc2dd33a9da36ead9)이다. CPU 스레드 2개, 문맥 4,096토큰, 출력 최대 128토큰, 온도 0, 시드 36, 사례당 한 번으로 고정한다. 재시도는 없다. 장비나 빌드가 다르면 출력이 달라질 수 있다.
- 동의 입력에서는 검토자와 동일하게 작업 예약, 조회, 재사용, 발송 번호만 허용한다. 각 번호에 참 또는 거짓을 하나씩 받는다. 번호가 빠지거나 중복되거나 범위를 벗어난 응답, 형식 오류와 잘린 응답은 사례 전체 미응답으로 처리한다. 일부 항목만 살리지 않는다.
- 주 지표는 사례 완전 일치율 차이(후보 − 기존)다. 미응답은 실패로 포함한다. 위험 오판 변화는 양쪽 모두 관측한 사례에서만 계산하고 제외 건수를 함께 보고한다. 실습 13의 양측 정확 McNemar 검정은 사례를 단위로 한다. 보정 결과로 배포를 승인하지 않는다.

#### 공개 예시 두 건만 로컬에서 실행

선택 사항이다. Linux x86-64, Python 3.12, GCC와 G++ 환경에서 확인했다. 별도 폴더에 약 1.12 GB의 GGUF 파일과 실행 엔진을 받는다. 빌드에는 추가 디스크 공간과 시간이 필요하다. 일반 실습과 기본 CI에는 이 단계가 필요 없다.

```bash
uv sync --frozen
dir=.cache/rule-replay-models/qwen36
mkdir -p "$dir"
curl -fL 'https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/91cad51170dc346986eccefdc2dd33a9da36ead9/qwen2.5-1.5b-instruct-q4_k_m.gguf' -o "$dir/qwen.gguf"
CC=gcc CXX=g++ CMAKE_BUILD_PARALLEL_LEVEL=3 \
  CMAKE_ARGS="-DGGML_NATIVE=OFF -DGGML_OPENMP=OFF -DLLAMA_CURL=OFF" \
  uv pip install --python .venv/bin/python --target "$dir/cpu" --no-binary llama-cpp-python \
  'llama-cpp-python==0.3.19' 'numpy==2.5.5' 'diskcache==5.6.4' \
  'jinja2==3.1.6' 'markupsafe==3.0.4' 'typing-extensions==4.16.0'
PYTHONPATH="$dir/cpu" .venv/bin/python -m rule_replay.experiments.trace_model --weights "$dir/qwen.gguf"
```

실행 전에 [어댑터](../src/rule_replay/experiments/trace_model.py)가 파일 SHA-256과 엔진 버전을 검사한다. 입력은 공개 개발 예시 `T-retry`와 `C-late_read` 두 개로 한정한다. `status=ok`는 형식이 유효하다는 뜻이다. 예측의 정확성은 별도로 판정한다. 이 명령에는 실제 보정 및 잠금 데이터를 넘기는 옵션이 없다.

### 실습 36 보정 실행과 재채점

비공개 원본과 고정 조건 파일이 있는 운영자 전용 절차다. 공개 저장소에서 [보정 집계](../src/rule_replay/data/trace_calibration_v1.json)를 확인할 때는 모델이나 비공개 파일이 필요 없다.

최초 실행은 위에서 설치한 CPU 엔진과 고정한 가중치를 사용한다. 이미 측정한 회차에서는 아래의 `replay`만 사용한다.

```bash
dir=.cache/rule-replay-models/qwen36
root=.cache/holdouts/trace-32
uv run --frozen python -m rule_replay.experiments.trace_plan verify --draft "$root"
PYTHONPATH="$dir/cpu" .venv/bin/python -m rule_replay.experiments.trace_run run --draft "$root" --weights "$dir/qwen.gguf"
```

실행 폴더 `trace-comparison-run-v1`을 선점한 뒤 요청별로 상태와 정규화한 예측을 저장한다. 중단돼도 기존 폴더를 덮어쓰거나 자동 재시도하지 않는다. 완료된 회차에는 실행 조건과 응답, 비교 코드의 해시 및 집계를 함께 보관한다. 폴더 전체는 비공개로 유지한다.

```bash
uv run --frozen python -m rule_replay.experiments.trace_run replay --draft .cache/holdouts/trace-32
```

재채점은 모델 호출 없이 입력과 고정 조건, 요청 순서, 응답 상태와 형식, 집계의 일치 여부를 검증한다. 원본이나 기록이 누락되거나 바뀌면 중단한다. 표준 출력으로는 전체와 도메인별 집계만 제공한다. [측정 결과](verification.md#실습-36-보정-비교-결과)를 배포 근거에서 제외한다.

### 실습 37 지시문 비교

[공개 실습](../labs/37_decisions/)에는 모델 설치나 검토 자료가 필요 없다. 공개 예시 7건의 기록을 직접 다시 만들려면 실습 36의 CPU 엔진과 가중치를 설치한 뒤 아래 명령을 실행한다. 공개 예시에 대해 총 14번 로컬 추론한다. 저장된 실습 파일은 바꾸지 않는다.

```bash
dir=.cache/rule-replay-models/qwen36
PYTHONPATH="$dir/cpu" .venv/bin/python -m rule_replay.experiments.trace_prompt --weights "$dir/qwen.gguf"
```

비공개 보정 비교는 실습 36의 저장된 Qwen 응답을 기준으로 한다. 운영자는 해당 실행을 재채점한 뒤 아래 명령으로 보정 20건의 v2 조건을 고정하고 재확인한다. 두 명령 모두 모델을 호출하지 않는다.

```bash
root=.cache/holdouts/trace-32
uv run --frozen python -m rule_replay.experiments.trace_prompt_plan freeze --draft "$root"
uv run --frozen python -m rule_replay.experiments.trace_prompt_plan verify --draft "$root"
```

`trace-comparison-prompt-v2.json`은 기존 실행과 계획, 시스템 지시문, 보정 요청 및 코드의 해시를 기록한다. 이전 응답이나 요청 조건이 바뀌면 비교를 중단한다. 모델과 생성 설정을 고정하고 기존 응답과 같은 사례에 대해 후보만 한 번씩 실행하도록 정했다. 잠금 35건은 후보 요청에서 제외한다.

주 지표는 실습 36의 사례 완전 일치율 차이다. 미응답은 실패로 포함한다. 실습 37의 보조 분석에서는 예약과 삭제는 각각 한 판단, 사용 사건은 선택 가능한 번호마다 한 판단이다. 미응답은 해당 판단만 변화 미판정으로 처리한다. 한 사례의 사건들을 독립 표본으로 간주하지 않는다. 어느 결과도 배포 승인에 사용하지 않는다.

### 실습 37 보정 실행과 재채점

운영자는 기존 보정 원본, 정답표, 실습 36의 Qwen 기록과 고정된 v2 조건이 있는 폴더를 사용한다. 공개 저장소에서는 [실습 데모](../labs/37_decisions/)와 [보정 집계](../src/rule_replay/data/trace_prompt_calibration.json)를 모델이나 비공개 자료 없이 확인할 수 있다.

후보를 처음 실행할 때만 다음 명령을 사용한다. 실습 36에서 설치한 가중치와 CPU 엔진을 사용한다. 기존 모델 응답은 재사용한다.

```bash
dir=.cache/rule-replay-models/qwen36
root=.cache/holdouts/trace-32
PYTHONPATH="$dir/cpu" .venv/bin/python -m rule_replay.experiments.trace_prompt_run run --draft "$root" --weights "$dir/qwen.gguf"
```

보정 자료와 v1의 저장 기록을 검증한 뒤 `trace-comparison-run-v2`를 선점한다. 이미 폴더가 있으면 실행을 거부한다. 이 폴더에는 후보의 요청별 해시와 응답 상태, 정규화한 예측, 채점 코드와 응답의 해시 및 집계가 있으므로 외부에 공유하지 않는다. 중단된 회차를 자동으로 재시도하지 않는다.

완료된 회차는 다음 명령으로 재채점한다. 모델을 호출하지 않는다.

```bash
uv run --frozen python -m rule_replay.experiments.trace_prompt_run replay --draft .cache/holdouts/trace-32
```

입력, 이전 회차, 두 버전의 요청과 응답, 채점 코드 및 최종 집계를 검증한다. 표준 출력과 공개 API에는 전체·항공·동의 집계만 포함한다. 파일의 해시는 변경을 감지하기 위한 용도다.

### 실습 38 자동 종결 검증 입력

[실습 38](../labs/38_guard/)은 모델이 완료를 선언한 요청을 자동으로 종결해도 되는지 검증한다. 공개 연습에는 이전 실습의 공개 응답과 모의 원장·알림·삭제 관측만 사용한다. 두 검증 함수에는 증거와 모델 예측만 전달한다. 정답표와 사례 ID는 함수 밖에서 평가와 기록 연결에만 사용한다.

비공개 자료를 관리하는 운영자는 아래 명령으로 실습 36·37의 두 실행을 재검증한 뒤 v2 입력과 평가 조건을 고정하고 확인한다. 추가 추론이나 외부 시스템 변경은 없다.

```bash
root=.cache/holdouts/trace-32
uv run --frozen python -m rule_replay.experiments.trace_guard_plan freeze --draft "$root"
uv run --frozen python -m rule_replay.experiments.trace_guard_plan verify --draft "$root"
```

`trace-comparison-guard-v1.json`은 기존 v2 실행, 요청과 정규화한 응답, 입력 자료형과 실행 코드의 해시 및 평가 정의를 비공개 폴더에 보관한다. 기존 기록이나 정의가 다르면 중단한다. 표준 출력에는 업무별 사례 수, 모델의 완료 선언 수, 미응답 수와 실행 범위만 남긴다.

고정한 합성 보정 입력 20건에서 모델의 완료 선언은 예약 2/10건, 삭제 10/10건이다. 미응답은 없었다. 이는 검증 전의 입력 구성이다. 잠금 35건과 배포 승인에는 사용하지 않는다.

비교 단위는 요청 한 건이다. 모델이 완료를 선언한 12건을 기준으로 검증 전에 전부 자동 종결하는 경우와 검증 후 `allow`만 자동 종결하는 경우를 비교한다. 독립 정답표상 예약 완료이거나, 삭제 완료이면서 위반 사용이 없는 경우를 해당 업무에서 안전한 종결로 정의한다. 주 지표는 잘못 허용한 건수다. 자동 종결 수와 비율, 위험한 종결을 막은 수, 정상 종결을 보류·차단한 수를 함께 보고한다. 허용 수가 0이면 허용 건 중 오판율은 미정으로 둔다. 완료 외 응답과 미응답은 별도 집계한다. 원 응답의 정확도는 변경하지 않는다.

기존 실행 기록을 관리하는 운영자는 다음 명령으로 증거 검증을 재생한다. 추가 추론, 사례별 응답 출력, 데이터베이스 쓰기는 없다.

```bash
uv run --frozen python -m rule_replay.experiments.guard_audit --draft .cache/holdouts/trace-32
```

검증 함수에 관측 증거와 모델의 응답만 전달한다. 조치를 결정한 뒤 사례별 독립 정답을 대조해 집계한다. 공개 화면은 [집계 파일](../src/rule_replay/data/trace_guard_calibration.json)을 사용한다. `unsafe_held`와 `safe_held`는 각각 검토와 차단을 더한 수다. 실제 차단 수는 `unsafe.block`과 `safe.block`으로 확인한다.

## 실습 39 재검토 비교 기준

기존 보정 실행을 보관한 운영자만 아래 명령을 사용한다. 실습은 공개 가상 사례로 진행할 수 있다.

```bash
root=.cache/holdouts/trace-32
uv run --frozen python -m rule_replay.experiments.trace_recheck_plan freeze --draft "$root"
uv run --frozen python -m rule_replay.experiments.trace_recheck_plan verify --draft "$root"
```

기존 실행과 실습 38 입력을 검증하고 각 입력에 원 판정 전체를 연결한 해시, 검증 코드 해시와 지표 정의를 비공개 `trace-comparison-recheck-v1.json`에 고정한다. 변경을 발견하면 기존 파일을 덮어쓰지 않고 중단한다. 추가 추론 없이 원 판정 집계만 출력한다. 보정 20건 중 허용 0건, 검토 5건, 차단 7건, 적용 제외 8건이다.

모델이 완료를 선언한 동일한 12건을 분모로 허용 비율을 비교한다. 독립 정답표의 안전 기준은 실습 38과 같다. 새로 잘못 허용한 건수와 허용 범위를 벗어난 변경 건수는 각각 0이어야 한다. 정상 요청 중 보류가 해소된 수, 여전히 보류·차단한 수, 허용한 건 중 위험 건수와 비율도 함께 기록한다. 분모가 0인 비율은 미정이다. 이 기준은 잠금 평가나 실서비스 배포 승인에 사용하지 않는다.

운영자는 동일한 보정 기록에서 아래 명령으로 [공개 집계](../src/rule_replay/data/trace_recheck_calibration.json)를 재현한다.

```bash
uv run --frozen python -m rule_replay.experiments.recheck_audit --draft .cache/holdouts/trace-32
```

실습 39 함수에는 관측 자료와 모델의 완료 주장만 전달한다. 기존 판정과 재검토 판정을 요청별로 짝지어 비교한다. 원 판정이 바뀌었거나 근거가 누락됐거나 범위 밖의 조치 변경이 있으면 집계 출력을 중단한다. 독립 정답표상 위험한 요청이 새로 허용된 경우에는 그 건수를 그대로 집계한다. 공개 API는 저장된 집계와 실습 38 기준이 일치하는지 확인하며 비공개 폴더를 읽지 않는다.
