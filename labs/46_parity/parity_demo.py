"""Compare a fresh reference with a disposable local copy or a user-selected staging directory."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

from parity import check_build

from rule_replay.showcase.build import build
from rule_replay.showcase.inputs import observe

SCENARIOS = ("clean", "changed", "extra", "missing", "mixed", "flags", "combined")


def stage(site: Path, scenario: str, commit: str):
    """Inject faults only into the scratch copy created by this demo."""
    if scenario in ("changed", "combined"):
        path = site / "demo.css"
        data = path.read_bytes()
        path.write_bytes(b" " + data[1:])
    if scenario in ("extra", "combined"):
        (site / "debug.txt").write_text("synthetic fixture", encoding="utf8")
    if scenario == "missing":
        (site / "mark.svg").rename(site.parent / "absent-mark.svg")
    if scenario in ("mixed", "flags", "combined"):
        path = site / "evidence.json"
        doc = json.loads(path.read_bytes())
        if scenario in ("mixed", "combined"):
            doc["commit"] = ("0" if commit[0] != "0" else "1") + commit[1:]
        if scenario in ("flags", "combined"):
            doc["read_only"] = False
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--scenario", choices=SCENARIOS, default="clean")
    group.add_argument("--site", type=Path, help="읽기 전용으로 조사할 로컬 공개 후보 폴더")
    parser.add_argument("--check", action="store_true", help="직접 작성한 함수로 대조")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        expected = build(root / "reference")
        site = args.site
        if site is None:
            site = copytree(root / "reference" / "site", root / "candidate")
            stage(site, args.scenario, expected.commit)
        actual = observe(site)
        output = {
            "expected": expected.model_dump(mode="json"),
            "actual": {
                "files": [f.model_dump() for f in actual.files],
                "html_commit": actual.html_commit,
                "data_commit": actual.data_commit,
                "read_only": actual.read_only,
                "release_evidence": actual.release_evidence,
            },
        }
        code = 0
        if args.check:
            result = check_build(expected, actual)
            output["check"] = asdict(result)
            code = 0 if result.matches else 1
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return code


if __name__ == "__main__":
    raise SystemExit(main())
