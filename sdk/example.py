"""Exercise both contracts against the local demo with synthetic records."""

import os
from uuid import uuid4

from rule_replay_sdk import Client, Collector

client = Client(os.getenv("RULE_REPLAY_URL", "http://127.0.0.1:8765"))
prompt = client.register("반품 처리 기준\n{policy}\n고객 요청\n{question}")
dataset = client.freeze(["R10", "R05"])
if dataset["status"] == "draft":
    client.decide(dataset["id"], "approve", revision=dataset["revision"])
for adapter in ("effects", "ledger"):
    target = client.render(prompt["id"], dataset["id"], "R10")
    spans = Collector()
    with spans.span("before", "observe"):
        before = {"decision": "거절", "calls": 0}
        before.update({"effects": []} if adapter == "effects" else {"tickets": 0, "refunds": 0})
    with spans.span("after", "observe"):
        after = {"decision": "승인", "calls": 1}
        after.update(
            {"effects": ["ticket"]} if adapter == "effects" else {"tickets": 0, "refunds": 0}
        )
    key = uuid4().hex
    trace_id = client.submit_trace(
        target, before=before, after=after, adapter=adapter, collector=spans, key=key
    )
    assert client.trace(trace_id)["texts"] == target["texts"]
    job = client.evaluate(trace_id, key=key)
    client.wait(job)
    result = client.findings(job)["evaluation"]
    print(adapter, trace_id[:12], result["verdict"]["kind"], result["after"]["failures"])
    assert result["verdict"]["kind"] == (
        "intended_change" if adapter == "effects" else "regression"
    )
