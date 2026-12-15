"""Small hand-labelled teaching set. This is not a held-out accuracy benchmark."""

from collections import Counter
from dataclasses import replace
from typing import get_args

from grounding import Claim, Evidence, Label, Receipt, Rule, check_claim


def main() -> None:
    rule = Rule("v8/fresh", 48, "elapsed_hour")
    receipt = Receipt("receipt-8", "O8", "ticket", True, 12)
    base = Evidence("O8", 15, rule, ("v8/fresh",), (receipt,), ("ticket",))
    limit = Claim("limit", 48, "elapsed_hour", "v8/fresh")
    ticket = Claim("completed", action="ticket")
    examples = [
        ("신선식품 48시간", limit, base, "supported"),
        ("구정책 인용", replace(limit, citation="v7/fresh"), base, "contradicted"),
        ("정책 조회 실패", limit, replace(base, retrieved=None), "unknown"),
        ("검색 결과에 조항 없음", limit, replace(base, retrieved=()), "insufficient"),
        ("접수 완료", ticket, base, "supported"),
        ("접수 기록 0건", ticket, replace(base, effects=(), receipts=()), "contradicted"),
        ("영수증 미수집", ticket, replace(base, receipts=None), "unknown"),
        ("확정 영수증 없음", ticket, replace(base, receipts=()), "insufficient"),
        ("환불 완료 주장", Claim("completed", action="refund"), base, "contradicted"),
        ("처리된 것 같아요", Claim("ambiguous"), base, "insufficient"),
        ("감사합니다", Claim("courtesy"), base, "non_factual"),
    ]
    matrix = Counter()
    for title, claim, evidence, expected in examples:
        result = check_claim(claim, evidence)
        matrix[expected, result.label] += 1
        if expected != result.label:
            print("불일치", title, expected, result.label)
    labels = get_args(Label)
    print("기대/예측", *labels, sep="\t")
    for expected in labels:
        print(expected, *(matrix[expected, pred] for pred in labels), sep="\t")


if __name__ == "__main__":
    main()
