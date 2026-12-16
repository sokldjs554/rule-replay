"""Sample one active sandbox release at server-timed intervals. Never promote automatically."""

import argparse
import time

from fastapi import HTTPException

from rule_replay import db
from rule_replay.release import service


def tick(engine, key):
    with engine.begin() as conn:
        events = service.history(conn, key)
        first = events[0]
        proof = service.collect(conn, first.evidence, first.review_id, first.holdout_id)
        now = service.now()
        release = service.view(key, events, proof, now)
        if not release.candidate_percent or not release.progress:
            return release, 0
        if now >= release.progress.next_at:
            release = service.transition(
                conn,
                key,
                "observe",
                service.Observation(bundle=first.bundle, revision=release.revision, mode="normal"),
            )
        return release, max(1, release.progress.next_at - now) if release.progress else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release_id")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    engine = db.make_engine()
    try:
        while True:
            try:
                release, delay = tick(engine, args.release_id)
            except HTTPException as exc:
                if exc.status_code != 409 or args.once:
                    raise
                time.sleep(3)
                continue
            print(release.revision, release.candidate_percent, release.progress, flush=True)
            if not delay or args.once:
                return
            time.sleep(delay)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
