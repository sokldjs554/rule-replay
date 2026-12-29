"""저장소, 네트워크, 실제 Slack 키 없이 합성 입력으로 실행한다."""

import argparse

from alert_inputs import EXAMPLES
from alert_policy import decide

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decide", action="store_true")
    options = parser.parse_args()
    for row in EXAMPLES:
        print(row, "→", decide(row) if options.decide else "입력 확인")
