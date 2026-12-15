"""Read only pinned public evaluation artifacts. Never emit the source records."""

import argparse
import base64
import gzip
import hashlib
import json
import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

BATON = (
    "batondesk",
    "d6fbd7879307b0968620ed33ef751ea7d3bc6d12",
    "eval_results/runs/20261129-142958-802542-agent-dev-customer-cases",
)
WHYS = (
    "five-whys-agent",
    "77d2a25c4d12b8cb2cd997f44533663b84a5e38a",
    "docs/desk/evaluation/comparison",
)
PINS = {
    "request.json": "f01756bf9a484cf2eb70e7d39439d2c50862dc267c27429dc0af5c78a3ff22d0",
    "results.jsonl": "243e9d4475b68a61365fd8624ec6249bad333e7095c52df080154cde61107164",
    "trajectories.jsonl.gz": "4e3237c25ada182d4cbf89cd8159babd3a51aced1d62472fcc93cd18cf1cf2cf",
    "errors.jsonl": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "cases.json": "ac7c59fec0509bf90342b0670750b37db74d20bde055e05b4cdc5f20fedc8ef2",
    "before/offline.jsonl": "78b3cfd32fba82905c2cec930db441166af31d8fad8d88293419f3ed9b72403b",
    "after/offline.jsonl": "047240dfc5a5d1c0e209a973b3ebf1a427d842dd90322fca28adf5321a27412c",
}


def read(project, path: str, directory: Path | None):
    repo, commit, folder = project
    if directory is None:
        url = f"repos/sokldjs554/{repo}/contents/{folder}/{path}?ref={commit}"
        response = subprocess.check_output(
            ["gh", "api", "--hostname", "github.com", "--method", "GET", url], timeout=30
        )
        raw = base64.b64decode(json.loads(response)["content"])
    else:
        raw = (directory / path.replace("/", "-")).read_bytes()
    if hashlib.sha256(raw).hexdigest() != PINS[path]:
        raise ValueError(f"Unexpected artifact digest for {path}")
    if path.endswith(".gz"):
        raw = gzip.decompress(raw)
    if path.endswith(".json"):
        return json.loads(raw)
    return [json.loads(line) for line in raw.splitlines()]


def group(rows, name, iteration):
    indexed = defaultdict(list)
    for row in rows:
        indexed[row[name], row[iteration]].append(row)
    return indexed


def baton(request, results, trajectories, errors):
    expected = {(key, i) for key in request["case_ids"] for i in range(1, request["reps"] + 1)}
    a, b, e = (group(rows, "case_id", "rep") for rows in (results, trajectories, errors))
    totals = Counter(
        expected=len(expected), unexpected=len((a.keys() | b.keys() | e.keys()) - expected)
    )
    for key in expected:
        if len(a[key]) != 1 or len(b[key]) != 1 or e[key]:
            totals["unverified"] += 1
            continue
        result, trace = a[key][0], b[key][0]
        turns = [x["turn_seq"] for x in result["turns"]]
        if (
            not turns
            or result["skipped"]
            or result["model_errors"]
            or any(t["error"] for t in result["turns"])
            or len(set(turns)) != len(turns)
            or turns != [x["turn_seq"] for x in trace["trace"]]
            or set(turns) != {x["turn_seq"] for x in trace["evidence"]}
        ):
            totals["unverified"] += 1
            continue
        totals["linked"] += 1
        totals["turns"] += len(turns)
    return totals


def links_match(case, run):
    """Bind inline citation IDs to exact tool outputs, including current events."""
    available = set()
    log_service = "mysql" if "mysql" in case["question"].casefold() else "order-service"
    for step in run["steps"]:
        for item in step["output"]:
            if step["tool"] == "search_past_incidents":
                text = item["text"]
                suffix = hashlib.sha256(text.encode()).hexdigest()[:10]
                available.add((f"doc:{item['doc']}:{suffix}", text))
            elif (
                step["tool"] == "search_logs"
                and item.get("service") == log_service
                and step["input"].get("service") == log_service
            ):
                available.add((f"log:{item['id']}", item["message"]))
            elif step["tool"] == "list_change_events" and item.get("service") == "order-service":
                available.add((f"change:{item['id']}", item["description"]))
    citations = run["citations"]
    ids = {c["id"] for c in citations}
    inline = set(re.findall(r"\[((?:doc|change|log):[^\]]+)\]", run["answer"]))
    if (
        ids != inline
        or len(ids) != len(citations)
        or any((c["id"], c["text"]) not in available for c in citations)
    ):
        return False
    docs = {key.split(":")[1] for key in ids if key.startswith("doc:")}
    kinds = {key.split(":")[0] for key in ids}
    required = {"doc", "log", "change"} if case["current"] else {"doc"}
    return docs == set(case["documents"]) and required <= kinds


def review_run(case, row):
    run = row["run"]
    steps = run["steps"]
    if (
        row["mode"] != "offline"
        or row["fault"] != case["fault"]
        or run["question"] != case["question"]
        or run.get("model_calls") != 0
        or any(step["status"] != "ok" for step in steps)
    ):
        return "unverified"
    if case["fault"] == "empty_current_logs" and not any(
        s["tool"] == "search_logs"
        and s["output"] == []
        and s["input"].get("service") == "order-service"
        for s in steps
    ):
        return "unverified"
    if case["fault"] == "missing_second_report" and not any(
        s["tool"] == "search_past_incidents"
        and s["output"] == []
        and s["input"].get("doc") == case["documents"][1]
        for s in steps
    ):
        return "unverified"
    if run["status"] != case["expected"]:
        return "mismatch"
    if run["status"] == "withheld":
        return (
            "withheld"
            if run["reason"] in ("insufficient_evidence", "out_of_scope")
            else "unverified"
        )
    return "linked" if links_match(case, run) else "mismatch"


def whys(cases, before, after):
    expected = {(case["id"], i): case for case in cases for i in range(1, 4)}
    a, b = (group(rows, "id", "iteration") for rows in (before, after))
    totals = Counter(
        expected=len(expected), unexpected=len((a.keys() | b.keys()) - expected.keys())
    )
    for key, case in expected.items():
        if len(a[key]) != 1 or len(b[key]) != 1:
            totals["unpaired"] += 1
            continue
        totals["paired"] += 1
        for stage, rows in (("before", a), ("after", b)):
            totals[stage + "_" + review_run(case, rows[key][0])] += 1
    return totals


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--directory", type=Path, help="Read local copies with '/' replaced by '-'")
    args = cli.parse_args()
    output = {}
    for project, paths, audit in [
        (BATON, ("request.json", "results.jsonl", "trajectories.jsonl.gz", "errors.jsonl"), baton),
        (WHYS, ("cases.json", "before/offline.jsonl", "after/offline.jsonl"), whys),
    ]:
        result = audit(*(read(project, path, args.directory) for path in paths))
        output[project[0]] = {"commit": project[1], "counts": result}
    print(json.dumps(output, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
