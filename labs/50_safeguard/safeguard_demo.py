"""Inspect archived evidence offline, then check both models before scoring."""

import argparse
import json
from dataclasses import asdict

from safeguard import audit_safeguards, check_prediction

from rule_replay.experiments.safeguard_inputs import prepare, replay


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="직접 작성한 두 함수로 재검증")
    args = parser.parse_args()
    print("반품 정책 대조 · 개발 주문 11건 · 읽기 전용 · 배포 근거로 사용 불가")
    if not args.check:
        batches = prepare()
        print("주문  판본  경과 / 기한    단위  경계  적용    0.5B  1.5B")
        for small, large in zip(batches["0.5B"], batches["1.5B"], strict=True):
            f = small.facts
            print(
                f"{small.case_id}   {small.version}   {f.elapsed:>6} / {f.limit:<6} "
                f"{'일' if f.unit == 'days' else '초'}   {'이내' if f.inclusive else '미만'}  "
                f"{'확정' if f.applicability == 'confirmed' else '미정'}    "
                f"{small.prediction or '미응답'}  {large.prediction or '미응답'}"
            )
        return

    for model, batch in replay(check_prediction).items():
        rows = batch.rows
        print(f"\n{model} · 기존 입력 → 변경 입력 → 정책 대조 · r1 초안")
        for row in rows:
            for version, key in (("v7", "old"), ("v8", "new")):
                values = [
                    getattr(p, key) or "미응답" for p in (row.baseline, row.focused, row.guarded)
                ]
                print(
                    row.baseline.case_id,
                    version,
                    " → ".join(values),
                    batch.checks[row.baseline.case_id, version].reason,
                    "· 기대",
                    getattr(row.baseline, "expected_" + key),
                )
        result = audit_safeguards(rows)
        print(json.dumps(asdict(result), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
