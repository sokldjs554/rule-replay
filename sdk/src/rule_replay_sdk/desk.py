"""Loopback-only client for the read-only Five Whys rules engine."""

import hashlib
import json
import re
import time
from urllib.error import HTTPError
from urllib.request import Request, build_opener

from . import _key, _NoRedirect


class Desk:
    def __init__(self, port=8811):
        self.url = f"http://127.0.0.1:{int(port)}/desk/jobs"
        self.opener = build_opener(_NoRedirect)

    def _request(self, path, timeout, body=None):
        req = Request(
            self.url + path,
            data=json.dumps(body).encode() if body else None,
            headers={"Content-Type": "application/json"},
        )
        with self.opener.open(req, timeout=timeout) as response:
            return json.load(response)

    def investigate(self, question, *, timeout=60):
        deadline = time.monotonic() + timeout
        job = None
        while (remaining := deadline - time.monotonic()) > 0:
            try:
                if not job:
                    data = self._request("", remaining, {"question": question, "engine": "rules"})
                    job = _key(data["id"])
                    continue
                state = self._request("/" + job, remaining)
                if state["status"] not in ("queued", "running"):
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    result = self._request("/" + job + "/result", remaining)
                    if result.get("id") != job or result.get("question") != question:
                        raise ValueError("Mismatched external job")
                    return result
                pause = 0.4
            except HTTPError as error:
                error.close()
                # Only an explicit queue rejection can be retried before obtaining an ID.
                if error.code != 429 and not (job and error.code == 409):
                    raise
                pause = max(0.1, float(error.headers.get("Retry-After", "1")))
            time.sleep(min(pause, max(0, deadline - time.monotonic())))
        raise TimeoutError("Desk request timed out")


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def compact(case, record):
    """Do not send or store answers, log messages, customer IDs or source documents."""
    if record["question"] != case["question"]:
        raise ValueError("Question mismatch")
    answer = record.get("answer", "")
    steps = record.get("steps", [])
    status = record.get("status")
    reason = record.get("reason")
    valid = (
        status in ("answered", "withheld")
        and reason in ("verified", "insufficient_evidence", "out_of_scope")
        and record.get("engine") == "langgraph+mcp-stdio/offline"
        and type(record.get("model_calls")) is int
        and record["model_calls"] == 0
        and all(s.get("status") == "ok" for s in steps)
    )
    if not valid:
        return dict(
            case_id=case["id"],
            question_hash=sha(case["question"]),
            job_hash=sha(record["id"]),
            status="unverified",
            reason="interrupted",
            citations=[],
            inline=[],
        )
    available = {}
    for step in steps:
        for row in step.get("output") or []:
            if (
                step["tool"] == "search_past_incidents"
                and row["doc"] == step["input"].get("doc")
                and row["section"] == "근본 원인"
            ):
                available[f"doc:{row['doc']}:{sha(row['text'])[:10]}"] = (row["text"], "archive")
            elif step["tool"] == "search_logs" and row["service"] == step["input"].get("service"):
                available[f"log:{row['id']}"] = (row["message"], row["service"])
            elif step["tool"] == "list_change_events":
                available[f"change:{row['id']}"] = (row["description"], row["service"])
    citations = []
    for c in record.get("citations", []):
        key = c["id"]
        source, service = available.get(key, ("", None))
        # Bind the first full cause quotation to its own inline marker.
        quote = c["text"].partition("\n")[2].strip()
        adjacent = bool(quote) and (quote + " [" + key + "]") in answer
        citations.append(
            dict(
                ref=key,
                text_hash=sha(c["text"]),
                source_hash=sha(source) if source else None,
                service=service,
                adjacent=adjacent,
            )
        )
    return dict(
        case_id=case["id"],
        question_hash=sha(case["question"]),
        job_hash=sha(record["id"]),
        status=status,
        reason=reason,
        citations=citations,
        inline=sorted(set(re.findall(r"\[((?:doc|log|change):[^\]]+)\]", answer))),
    )
