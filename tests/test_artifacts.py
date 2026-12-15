from hashlib import sha256

import pytest

from rule_replay.adapters.artifacts import BATON, baton, links_match, read, review_run, whys


def test_digest_before_parse(tmp_path):
    (tmp_path / "request.json").write_bytes(b"not-json")
    with pytest.raises(ValueError, match="digest"):
        read(BATON, "request.json", tmp_path)


def test_pairing_ignores_external_grade_and_quarantines_bad_rows():
    request = {"case_ids": ["A"], "reps": 1}
    key = {"case_id": "A", "rep": 1}
    result = {
        **key,
        "skipped": None,
        "model_errors": [],
        "passed": False,
        "turns": [{"turn_seq": 1, "error": None}],
    }
    trace = {**key, "trace": [{"turn_seq": 1}], "evidence": [{"turn_seq": 1}]}
    assert baton(request, [result], [trace], [])["linked"] == 1
    for traces, errors in [
        ([], []),
        ([trace, trace], []),
        ([trace], [key]),
        ([{**trace, "evidence": []}], []),
    ]:
        assert baton(request, [result], traces, errors)["unverified"] == 1


def test_current_citations_require_matching_service_and_retrieved_text():
    case = {"question": "MySQL slow query", "documents": ["alpha"], "current": True}
    doc = "doc:alpha:" + sha256(b"quote").hexdigest()[:10]
    run = {
        "answer": f"[{doc}] [change:4] [log:9]",
        "citations": [
            {"id": doc, "text": "quote"},
            {"id": "change:4", "text": "deploy"},
            {"id": "log:9", "text": "slow"},
        ],
        "steps": [
            {"tool": "search_past_incidents", "output": [{"doc": "alpha", "text": "quote"}]},
            {
                "tool": "list_change_events",
                "output": [{"id": 4, "service": "order-service", "description": "deploy"}],
            },
            {
                "tool": "search_logs",
                "input": {"service": "mysql"},
                "output": [{"id": 9, "service": "mysql", "message": "slow"}],
            },
        ],
    }
    assert links_match(case, run)
    assert not links_match({**case, "question": "order-service"}, run)
    assert not links_match(case, {**run, "answer": run["answer"].replace("log:9", "log:8")})
    assert not links_match(case, {**run, "steps": run["steps"][:-1]})
    run["citations"][0]["text"] = "unrelated"
    assert not links_match(case, run)


def test_missing_fault_evidence_is_not_a_success():
    case = {"id": "A", "question": "q", "fault": "empty_current_logs", "expected": "withheld"}
    row = {
        "id": "A",
        "iteration": 1,
        "mode": "offline",
        "fault": case["fault"],
        "score": {"pass": True},
        "run": {
            "question": "q",
            "model_calls": 0,
            "status": "withheld",
            "reason": "insufficient_evidence",
            "steps": [],
        },
    }
    assert review_run(case, row) == "unverified"
    step = {
        "tool": "search_logs",
        "input": {"service": "order-service"},
        "status": "ok",
        "output": [],
    }
    row["run"]["steps"].append(step)
    assert review_run(case, row) == "withheld"
    assert whys([case], [row, row], [row])["unpaired"] == 3
    step["status"] = "error"
    assert review_run(case, row) == "unverified"
