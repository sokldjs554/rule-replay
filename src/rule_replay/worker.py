"""Run on the same database as the API with no provider credentials."""

import argparse
import logging
import time

from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from rule_replay import db, projects
from rule_replay.registry.jobs import perform_for


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Attempt one eligible job and exit")
    parser.add_argument("--project", help="Process only this project")
    args = parser.parse_args()
    keys = projects.keyring()
    if keys and args.project not in keys:
        parser.error("Select a configured --project")
    name = args.project or projects.DEFAULT
    if not projects.valid(name):
        parser.error("Invalid --project")
    engine = db.make_engine()
    try:
        with engine.connect() as conn:
            protected = conn.scalar(
                select(db.projects.c.require_auth).where(db.projects.c.id == name)
            )
        if protected is None or (protected and not args.project):
            parser.error("Select a provisioned --project")
        while True:
            try:
                worked = perform_for(name, engine)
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
