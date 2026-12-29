"""Project credentials at the HTTP boundary and task-local storage scope."""

import json
import os
import re
import secrets
from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar

from fastapi import Depends, HTTPException, Request

DEFAULT = "commerce"
_current = ContextVar("rule_replay_project", default=DEFAULT)
ROLES = ("read", "evaluate", "approve", "owner")
Keyring = dict[str, dict[str, str]]


def current() -> str:
    return _current.get()


def valid(name: str) -> bool:
    return bool(re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", name))


@contextmanager
def project(name: str):
    """Bind only after authentication or from a trusted operator command."""
    if not valid(name):
        raise ValueError("Invalid project identifier")
    token = _current.set(name)
    try:
        yield
    finally:
        _current.reset(token)


def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate configuration entry")
    return dict(pairs)


def keyring(settings: Mapping[str, str] = os.environ) -> Keyring | None:
    raw = settings.get("RR_PROJECT_KEYS")
    if raw is None:
        return None
    try:
        if any(settings.get(f"RR_{role.upper()}_TOKEN") for role in ROLES):
            raise ValueError
        keys = json.loads(raw, object_pairs_hook=_unique)
        if not isinstance(keys, dict) or not keys:
            raise ValueError
        seen = set()
        for name, grants in keys.items():
            if not valid(name) or not isinstance(grants, dict) or not grants:
                raise ValueError
            for role, value in grants.items():
                if (
                    role not in ROLES
                    or not isinstance(value, str)
                    or not re.fullmatch(r"[a-zA-Z0-9_-]{32,128}", value)
                    or value in seen
                ):
                    raise ValueError
                seen.add(value)
    except (ValueError, RecursionError):
        raise ValueError("Invalid RR_PROJECT_KEYS or conflicting legacy tokens") from None
    return keys


def authenticate(request: Request, keys: Keyring | None) -> tuple[str, str | None]:
    names = request.headers.getlist("X-Project")
    bearer = request.headers.getlist("Authorization")
    if keys is None:
        if names in ([], [DEFAULT]) and len(bearer) <= 1:
            return DEFAULT, None
    elif len(names) == len(bearer) == 1:
        for role, secret in keys.get(names[0], {}).items():
            if secrets.compare_digest(bearer[0].encode(), ("Bearer " + secret).encode()):
                return names[0], role
    raise HTTPException(403, "프로젝트 권한이 없습니다.")


def require(scope: str):
    """Legacy registry permissions remain active outside multi-project mode."""

    def check(request: Request):
        if request.state.project_role not in (None, "owner", scope):
            raise HTTPException(403, "이 작업의 권한이 없습니다.")

    return Depends(check)
