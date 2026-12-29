# 실습 81 · 프로젝트 간 노출과 관측 누락 판정

서로 다른 두 프로젝트가 한 데이터베이스를 사용하는 상황을 검증한다. 요청이 거절됐더라도 데이터가 바뀌었다면 노출로 처리해야 한다. 반대로 서버 장애로 응답을 확인할 수 없을 때는 격리가 검증됐다고 말할 수 없다.

## 직접 작성할 파일

- `isolation.py`에서 `assess(probes: tuple[Probe, ...]) -> Assessment`를 구현한다.
- `test_isolation_custom.py`에서 파일에 적힌 두 상황을 모두 테스트한다.

`isolation_inputs.py`에서 `PLAN`, `Probe`, `Assessment`를 가져올 수 있다. 판정 함수는 인자만 사용하며 DB, 토큰, HTTP 요청에 접근하지 않는다.

## 입력과 검증 순서

`isolation_demo.py`는 임시 SQLite와 FastAPI 테스트 클라이언트로 두 프로젝트를 준비한다. 프롬프트 별칭 변경, 검토 투표, 배포 승인, 실험 취소를 양방향으로 시도한다. 각 관측은 원본 프로젝트, 다른 프로젝트, 리소스 종류를 묶은 `case`로 구분한다. 조회와 쓰기 전후에 두 프로젝트의 업무 테이블 전체를 비교한다.

1. 먼저 모든 입력을 검증한다. 바깥 값은 튜플, 각 원소는 `Probe`여야 한다. `case`는 `PLAN`의 튜플 중 하나로 8개가 순서와 관계없이 정확히 한 번씩 있어야 한다. 코드 4개는 각각 100~599의 정수 또는 `None`이다. 불리언은 정수로 받지 않는다. `changed`는 `bool` 또는 `None`만 가능하다. 하나라도 어긋나면 노출 여부에 앞서 `ValueError`를 발생시킨다.
2. `peer_read`, `mixed_read`, `peer_write` 중 하나라도 200~299이거나 `changed`가 참이면 해당 사례는 노출이다. 같은 사례에서 관측 누락이 있어도 `exposed`에만 넣는다.
3. 노출이 없는 사례는 아래 표의 모든 값이 정확히 일치해야 격리가 검증된다. 나머지는 `gaps`에 넣는다. `None`, 시간 초과, 예기치 않은 거절 코드도 여기에 포함된다.
4. `exposed`와 `gaps`에는 해당 `case`를 각각 한 번만 `PLAN` 순서로 담는다. 노출이 하나라도 있으면 상태는 `exposed`, 노출 없이 근거만 부족하면 `inconclusive`, 모두 검증되면 `isolated`다. 다른 사례의 누락 목록은 노출이 있어도 유지한다.

| 필드 | 정상 관측 | 의미 |
|---|---|---|
| `own_read` | 200 | 원본 프로젝트에서 실제 리소스 확인 |
| `peer_read` | 404 | 다른 프로젝트에서 원본 ID 조회 |
| `mixed_read` | 403 | 원본 토큰과 다른 프로젝트 ID 조합 |
| `peer_write` | 404 | 다른 프로젝트에서 원본 리소스 변경 시도 |
| `changed` | `False` | 위 교차 요청 전후에 DB 변경 없음 |

## 입출력 예시

```python
from dataclasses import replace
from isolation_inputs import PLAN, Probe

rows = tuple(Probe(case, 200, 404, 403, 404, False) for case in PLAN)
# assess(rows) → Assessment("isolated")
sample = (replace(rows[0], peer_read=200), replace(rows[1], own_read=None), *rows[2:])
# assess(sample) → Assessment("exposed", (PLAN[0],), (PLAN[1],))
```

## 저장소 루트에서 실행

```bash
uv sync --frozen
uv run --frozen python labs/81_isolation/isolation_demo.py
uv run --frozen pytest -q labs/81_isolation/test_isolation_setup.py
```

위 명령은 별도 서버, 실제 인증 키, 유료 API 없이 실행한다. 실습은 운영 DB를 사용하지 않는다.

```bash
uv run --frozen pytest -q labs/81_isolation
uv run --frozen python labs/81_isolation/isolation_demo.py --assess
uv run --frozen ruff check labs/81_isolation
uv run --frozen ruff format --check labs/81_isolation
```

구현 전에는 계약 테스트 34개가 `NotImplementedError`로 실패한다. 기본 CI는 준비 테스트만 실행한다. 제출 후 판정 함수와 직접 쓴 테스트를 검토해 통합한다.
