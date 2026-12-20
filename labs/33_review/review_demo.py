"""공개 모의 응답만 사용한다. 실제 검토자 답변이나 비공개 후보와 관련이 없다."""

import argparse

from review_blocks import review_blocks

from rule_replay.holdout.trace_review import ReviewedPair, load

SAMPLE = (
    ReviewedPair("A", "B", "same", "same"),
    ReviewedPair("C", "B", "same", "same"),
    ReviewedPair("A", "C", "different", "different"),
    ReviewedPair("D", "E", "unsure", "different"),
    ReviewedPair("F", "G", "same", "same"),
    ReviewedPair("H", "I", "different", "different"),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resolve", action="store_true")
    args = parser.parse_args()
    print("공개 양식의 비교 항목", len(load().pairs), "쌍")
    print("아래는 별도의 가상 응답입니다. 실제 검토·배포 근거에서 제외합니다.")
    for row in SAMPLE:
        print(row.left, "↔", row.right, "·", row.a, "/", row.b)
    if args.resolve:
        for block in review_blocks(SAMPLE):
            print(block.reason, "·", ", ".join(block.members))


if __name__ == "__main__":
    main()
