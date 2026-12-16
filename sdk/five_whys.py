"""Exercise the local rules endpoint. Emit only IDs, classifications and flags."""

import os
from collections import Counter
from uuid import uuid4

from rule_replay_sdk import Client
from rule_replay_sdk.desk import Desk

api = Client(
    os.getenv("RULE_REPLAY_URL", "http://127.0.0.1:8765"), token=os.getenv("RR_EVALUATE_TOKEN")
)
agent = Desk(int(os.getenv("FIVE_WHYS_PORT", "8811")))
counts = Counter()
for case in api.desk_cases():
    record = agent.investigate(case["question"])
    key = uuid4().hex
    trace = api.submit_desk(case, record, key=key)
    job = api.evaluate(trace, key=key)
    api.wait(job, timeout=60)
    result = api.findings(job)["evaluation"]
    kind = result["verdict"]["kind"]
    counts[kind] += 1
    print(case["id"], result["observed"], kind, result["issues"], job[:12], flush=True)
print(dict(counts))
raise SystemExit(0 if counts == {"matched": 25} else 1)
