"""Small stdlib client for paired, synthetic evidence. Never follow redirects with credentials."""

import json
import re
import time
from contextlib import contextmanager
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4


class APIError(Exception):
    def __init__(self, status, request_id, retry_after):
        self.status = status
        self.request_id = request_id
        self.retry_after = retry_after
        super().__init__(f"Rule Replay HTTP {status} (request {request_id})")


class EvaluationError(Exception):
    pass


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Collector:
    def __init__(self):
        self.spans = []

    @contextmanager
    def span(self, arm, operation):
        if arm not in ("before", "after") or operation not in (
            "lookup",
            "decision",
            "tool",
            "observe",
            "run",
        ):
            raise ValueError("Unknown span")
        start = time.perf_counter_ns()
        status = "error"
        try:
            yield
            status = "ok"
        finally:
            self.spans.append(
                dict(
                    arm=arm,
                    operation=operation,
                    status=status,
                    duration_ns=time.perf_counter_ns() - start,
                )
            )


def _key(value):
    if not isinstance(value, str) or not re.fullmatch("[A-Za-z0-9_-]{1,96}", value):
        raise ValueError("Invalid identifier")
    return value


def _pair(adapter, arm):
    fields = {"effects": {"effects"}, "ledger": {"tickets", "refunds"}}
    if adapter not in fields or set(arm) != fields[adapter] | {"decision", "calls"}:
        raise ValueError("Unexpected observation fields")
    if arm["decision"] not in ("승인", "거절", "검토"):
        raise ValueError("Invalid decision")
    for name in ("calls", "tickets", "refunds"):
        value = arm.get(name)
        if (value is not None or name == "calls") and (
            type(value) is not int or not 0 <= value <= 100
        ):
            raise ValueError("Expected an observation count")
    effects = arm.get("effects")
    if effects is not None and (
        not isinstance(effects, list) or any(x not in ("ticket", "refund") for x in effects)
    ):
        raise ValueError("Unknown write")
    return dict(arm)


class Client:
    def __init__(
        self, base_url="http://127.0.0.1:8765", *, token=None, project="commerce", timeout=10
    ):
        parsed = urlsplit(base_url)
        if (
            not parsed.hostname
            or parsed.username
            or parsed.query
            or parsed.fragment
            or parsed.scheme != "https"
            and not (
                parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
            )
        ):
            raise ValueError("Use HTTPS or HTTP on loopback")
        self._base = base_url.rstrip("/") + "/v1"
        self._opener = build_opener(_NoRedirect)
        self._headers = {"X-Project": _key(project), "Content-Type": "application/json"}
        if token:
            self._headers["Authorization"] = "Bearer " + token
        self._timeout = timeout

    def _request(self, path, body=None, *, method=None, key=None, timeout=None):
        headers = self._headers.copy()
        if key:
            headers["Idempotency-Key"] = _key(key)
        data = (
            None
            if body is None
            else json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
        )
        request = Request(self._base + path, data=data, headers=headers, method=method)
        try:
            with self._opener.open(request, timeout=timeout or self._timeout) as response:
                return json.load(response)
        except HTTPError as error:
            error.close()
            raise APIError(
                error.code, error.headers.get("X-Request-Id"), error.headers.get("Retry-After")
            ) from None

    def desk_cases(self):
        return self._request("/integrations/five-whys/cases")

    def submit_desk(self, case, record, *, key=None):
        from .desk import compact

        return self._request(
            "/integrations/five-whys/traces", compact(case, record), key=key or uuid4().hex
        )["id"]

    def registry(self):
        return self._request("/registry")

    def register(self, template, *, parent=None):
        if re.search(
            r"@|://|[A-Za-z0-9_-]{22,}|(?:\d[ .()-]*){7}|(?i:bearer|api[_ -]?key|password|sk-|ghp_)",
            template,
        ):
            raise ValueError("Synthetic templates only")
        return self._request("/artifacts", dict(template=template, parent=parent))

    def alias(self, name, prompt_id, *, revision):
        return self._request(
            "/aliases/" + _key(name), dict(prompt_id=prompt_id, revision=revision), method="PUT"
        )

    def check_splits(self, cases):
        return self._request("/registry/splits/check", dict(cases=list(cases)))

    def reserve_splits(self, cases, *, check_id):
        return self._request(
            "/registry/splits/reserve", dict(cases=list(cases), check_id=_key(check_id))
        )

    def freeze(self, cases, *, parent=None, review_id=None):
        return self._request(
            "/datasets", dict(cases=list(cases), parent=parent, review_id=review_id)
        )

    def decide(self, dataset_id, action, *, revision):
        return self._request(
            "/datasets/" + _key(dataset_id) + "/decisions", dict(action=action, revision=revision)
        )

    def render(self, prompt, dataset_id, case_id):
        return self._request(
            "/registry/render", dict(prompt=prompt, dataset_id=dataset_id, case_id=case_id)
        )

    def submit_trace(self, pin, *, before, after, adapter="effects", collector=None, key=None):
        body = {
            name: _key(pin[name]) for name in ("prompt_id", "dataset_id", "case_id", "render_hash")
        }
        body["pair"] = dict(
            adapter=adapter, before=_pair(adapter, before), after=_pair(adapter, after)
        )
        body["spans"] = collector.spans if collector else []
        return self._request("/traces", body, key=key or uuid4().hex)["id"]

    def trace(self, trace_id):
        return self._request("/traces/" + _key(trace_id))

    def evaluate(self, trace_id, *, key=None):
        return self._request(
            "/evaluations", dict(trace_id=_key(trace_id)), key=key or uuid4().hex
        )["id"]

    def wait(self, job_id, *, timeout=15, interval=0.15):
        if interval <= 0:
            raise ValueError("Expected a positive poll interval")
        deadline = time.monotonic() + timeout
        while (remaining := deadline - time.monotonic()) > 0:
            job = self._request(
                "/evaluations/" + _key(job_id), timeout=min(remaining, self._timeout)
            )
            if job["status"] == "completed":
                return job
            if job["status"] == "failed":
                raise EvaluationError(job["error"])
            time.sleep(min(interval, max(0, deadline - time.monotonic())))
        raise TimeoutError("Rule Replay evaluation timeout")

    def findings(self, job_id):
        return self._request("/evaluations/" + _key(job_id) + "/findings")
