"""Run on the same database as the API with no provider credentials."""

import argparse
import logging
import time

from sqlalchemy.exc import OperationalError

from rule_replay import db
from rule_replay.registry.jobs import perform


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Attempt one eligible job and exit")
    args = parser.parse_args()
    engine = db.make_engine()
    try:
        while True:
            try:
                worked = perform(engine)
            except OperationalError:
                if args.once:
                    raise
                logging.warning("Evaluation database unavailable")
                time.sleep(2)
                continue
            if args.once:
                return
            if not worked:
                time.sleep(0.5)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
