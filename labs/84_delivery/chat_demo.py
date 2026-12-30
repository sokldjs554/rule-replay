from argparse import ArgumentParser

from chat_delivery import assess
from chat_inputs import SAMPLE

if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--assess", action="store_true")
    args = parser.parse_args()
    print(SAMPLE)
    if args.assess:
        print(assess(SAMPLE))
