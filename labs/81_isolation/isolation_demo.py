"""Run the synthetic project drill without a live server or operator credentials."""

import argparse

from rule_replay.audit.isolation_trial import collect

__all__ = ["collect"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--assess", action="store_true", help="서비스와 같은 함수로 판정")
    args = parser.parse_args()
    rows = collect()
    for row in rows:
        print(row)
    if args.assess:
        from isolation import assess

        print(assess(rows))
