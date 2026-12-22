# 실습 46 · 공개 데모 빌드 일치 검증

검증한 웹 페이지는 최신인데 배포 폴더에는 이전 커밋의 데이터가 남았다. 반대로 버전 표시가 같아도 파일 한 개가 바뀌거나 공개하면 안 되는 파일이 섞일 수 있다. 두 상황을 구별하고 발견한 문제를 한 번에 보고한다.

[데스크톱 예시](../../docs/showcase-desktop.png) · [모바일 예시](../../docs/showcase-mobile.png) · [자료형과 파일 읽기](../../src/rule_replay/showcase/inputs.py) · [공개 검사](test_parity_contract.py)

## 시작하기

[제출한 두 함수](https://github.com/sokldjs554/rule-replay/commit/3f87a2e68019455407f9e4cc8038b89f220480af)를 [패키지](../../src/rule_replay/showcase/parity.py)에 그대로 옮겼다. 실습, 정적 데모 빌드와 독립 검증 명령이 같은 구현을 사용한다. Git 저장소 루트에서 실행한다.

```bash
uv sync --frozen
uv run --frozen pytest -q labs/46_parity tests/test_showcase_verification.py
uv run --frozen python labs/46_parity/parity_demo.py --scenario clean --check
```

실제 후보를 만들 때는 새 경로를 지정한다. 아래 두 번째 명령은 현재 커밋에서 기준을 다시 만들고, 첫 번째 명령이 기록한 공개 후보 파일들을 읽어 대조한다. 후보에 딸린 목록은 기준으로 사용하지 않는다.

```bash
uv run --frozen python -m rule_replay.showcase --output build/demo-46
uv run --frozen python -m rule_replay.showcase --verify build/demo-46/site
```

`--verify`는 일치하면 0, 불일치하면 1, 폴더 접근이나 기준 생성에 실패하면 2로 종료한다. 출력에는 차이가 난 파일명이 포함될 수 있다. 공개용 출력 폴더에만 사용한다.

화면을 보려면 아래 명령을 실행하고 브라우저에서 [로컬 데모](http://127.0.0.1:3192/)를 연다. 종료는 Ctrl+C다.

```bash
uv run --frozen python -m rule_replay.showcase --serve 3192
```

[실습 모듈](parity.py) · [직접 작성한 검사](test_parity_custom.py)

빌드에 쓰이는 패키지 소스, 데모 화면, 의존성 파일은 커밋 상태로 유지한다. 실습 폴더는 이 검사에서 제외된다.

## 무엇을 대조하나

[빌더](../../src/rule_replay/showcase/build.py)가 새 메모리 DB에서 합성 주문 6가지의 실행과 배포 판정을 수집한다. 공개 후보인 `site/`에는 `app.js`, `demo.css`, `evidence.json`, `index.html`, `mark.svg`만 둔다. 비교 기준인 `manifest.json`은 그 밖에 보관한다.

- `Manifest(commit, files)`는 현재 Git 커밋에서 독립적으로 만든 신뢰 기준이다. 실제 생성자는 키워드 인수를 쓴다. 커밋은 소문자 40자리이며 허용 파일 5개가 각각 한 번씩 있다.
- `Asset(name, size, sha256)`은 파일명, 바이트 수, SHA-256 문자열이다. `asset("app.js", b"demo")`로 만들 수 있다. 읽을 수 없는 항목은 `Asset(name="app.js", size=None, sha256=None)`이다. 크기 0과 미확인은 다르다.
- `Observation(files, html_commit, data_commit, read_only, release_evidence)`은 비교할 폴더의 관측값이다. HTML과 JSON에서 각각 커밋을 읽는다. 누락된 값이나 형식이 잘못된 메타데이터는 `None`이다.
- 파일 읽기와 해시 계산은 제공된 코드가 맡는다. 두 함수는 전달받은 값만 사용하며 파일, Git, 네트워크에 접근하지 않는다.

## 1. compare_assets

```python
def compare_assets(
    expected: tuple[Asset, ...], observed: tuple[Asset, ...]
) -> tuple[Difference, ...]: ...
```

입력 두 개가 각각 튜플이고 모든 원소가 `Asset`인지 확인한다. 위반하면 `ValueError`를 발생시킨다. 기준 목록은 검증된 `Manifest.files`로 주어진다. 관측 목록은 비어 있거나 같은 이름이 여러 번 등장할 수 있다.

기준과 관측에 나오는 이름 전체를 확인한다. 이름은 대소문자와 경로를 그대로 구별한다. 각 이름에 아래 우선순위를 적용하고 차이가 있으면 `Difference(name, issue)` 하나만 반환 목록에 넣는다.

| 순위 | issue | 조건 |
| --- | --- | --- |
| 1 | `duplicate` | 관측에서 같은 이름이 2회 이상 등장한다. 내용이 같거나 기준에 없는 이름이어도 적용한다. |
| 2 | `extra` | 기준에 없는 이름이다. 내용을 읽지 못했어도 적용한다. |
| 3 | `missing` | 기준에 있지만 관측에는 없다. |
| 4 | `unreadable` | 기준에 있으며 관측 항목의 크기와 해시가 모두 `None`이다. |
| 5 | `changed` | 읽은 파일의 크기 또는 해시 하나 이상이 다르다. |

결과는 **파일명 기준 Python 문자열 오름차순**으로 정렬한 튜플이다. 차이가 없으면 `()`다. 입력 순서, 특정 커밋, 특정 파일 크기에 의존하지 않는다.

```python
from rule_replay.showcase.inputs import FILES, asset

files = tuple(asset(name, b"sample") for name in FILES)
compare_assets(files, files[::-1])  # ()
compare_assets(files, files[1:] + (asset("debug.txt", b"x"),))
# (Difference("app.js", "missing"), Difference("debug.txt", "extra"))
```

```bash
uv run --frozen pytest -q labs/46_parity/test_parity_contract.py -k test_assets
```

## 2. check_build

```python
def check_build(expected: Manifest, actual: Observation) -> Check: ...
```

인수의 자료형이 다르면 `ValueError`를 발생시킨다. 1번 함수를 사용하고 모든 불일치 사유를 아래 순서대로 한 번씩 기록한다.

| 순서 | 사유 | 포함하는 조건 |
| --- | --- | --- |
| 1 | `files` | 1번 함수의 결과가 비어 있지 않다. |
| 2 | `html_commit` | 페이지 커밋이 기준과 다르거나 없다. |
| 3 | `data_commit` | 데이터 커밋이 기준과 다르거나 없다. |
| 4 | `mode` | 읽기 전용 표시가 정확한 불리언 `True`가 아니거나 배포 승인 근거 표시가 정확한 불리언 `False`가 아니다. |

양쪽 커밋이 서로 같아도 기준과 다르면 두 사유가 모두 필요하다. 커밋은 전체 40자리를 비교한다. 설정 두 개가 모두 잘못돼도 `mode`는 한 번이다. 안전 설정이 없거나 숫자·문자열로 들어오면 명시적으로 확인되지 않은 상태다.

`Check(matches, reasons, differences)`를 반환한다. 두 목록은 튜플이다. 사유가 없을 때만 `matches=True`다. `matches`는 로컬 빌드의 일치 여부다. 이 함수가 실제 배포를 수행하거나 승인하지 않는다.

```python
from rule_replay.showcase.inputs import Manifest, Observation

ref = Manifest(commit="a" * 40, files=files)
actual = Observation(files, "a" * 40, "b" * 40, True, False)
check_build(ref, actual)  # Check(False, ("data_commit",), ())
```

위 예시는 자료형을 직접 구성했다. 실제 데이터 파일을 바꾸면 바이트도 달라져 `files`가 함께 나온다.

| 데모 조건 | 기대 사유 |
| --- | --- |
| `clean` | 없음 |
| `changed` | files · 같은 크기의 CSS 내용 변경 |
| `missing` | files · 아이콘 누락 |
| `extra` | files · 추가 파일 |
| `mixed` | files, data_commit |
| `flags` | files, mode |
| `combined` | files, data_commit, mode |

```bash
uv run --frozen python labs/46_parity/parity_demo.py --scenario clean --check
uv run --frozen python labs/46_parity/parity_demo.py --scenario combined --check
```

일치하면 종료 코드 0, 차이를 발견하면 1이다. 따라서 두 번째 명령의 종료 코드 1은 예상한 결과다. 직접 만든 로컬 복사본은 `--site 경로 --check`로 확인할 수 있다. `--site`는 비교할 데모 폴더만 지정한다. 명령은 폴더를 수정하지 않으며 출력에 파일명이 포함된다.

## 3. 직접 작성한 테스트

`from parity import compare_assets, check_build`로 함수를 불러온다. 새 기준 파일은 `FILES` 순서로 `asset`을 사용해 만들고 필요한 자료형은 `rule_replay.showcase.inputs`에서 불러온다.

1. `test_duplicate_and_equal_length_change`에서 `app.js`의 내용을 바이트 수가 같은 다른 값으로 변경한다. `demo.css`는 원본과 다른 복사본을 함께 넣는다. 두 파일의 결과와 정렬 순서를 확인하고 관측 순서를 뒤집어도 같은지 검사한다.
2. `test_mixed_commit_and_missing_flags`에서 파일은 일치하게 둔다. 페이지와 데이터는 서로 같은 옛 커밋이며 기준과 마지막 한 자리만 다르게 만든다. 두 설정은 모두 `None`이다. 전체 `Check` 값을 검사하고 두 커밋만 고친 뒤에도 설정 문제로 일치하지 않는지 확인한다.

## 4. 통합 검증

```bash
uv run --frozen ruff format --check labs/46_parity src/rule_replay/showcase
uv run --frozen ruff check labs/46_parity
uv run --frozen pytest -q labs/46_parity
```

기본 CI에는 준비 검사 32개, 계약 검사 76개, 직접 작성한 검사 2개를 합친 **110개**가 포함된다. [통합 검사](../../tests/test_showcase_verification.py)는 불일치 시 공개 폴더 생성과 서버 시작을 차단하는지 확인한다. 데스크톱과 모바일에서는 로컬 서버가 제공하는 파일 5개를 다시 받아 대조한다.
