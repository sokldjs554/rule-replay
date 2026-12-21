"""Trusted build inventory and independently observed local staging files for lab 46."""

import json
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, StrictInt, model_validator

from rule_replay.models import Contract

FILES = ("app.js", "demo.css", "evidence.json", "index.html", "mark.svg")
MAX_BYTES = 512 * 1024
Issue = Literal["missing", "extra", "duplicate", "unreadable", "changed"]
Reason = Literal["files", "html_commit", "data_commit", "mode"]


class Asset(Contract):
    name: str = Field(min_length=1)
    size: StrictInt | None = Field(ge=0)
    sha256: str | None = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def complete(self) -> Self:
        if (self.size is None) != (self.sha256 is None):
            raise ValueError("File size and digest must be present together")
        return self


class Manifest(Contract):
    commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    files: tuple[Asset, ...]

    @model_validator(mode="after")
    def inventory(self) -> Self:
        if tuple(sorted(f.name for f in self.files)) != FILES or any(
            f.size is None or not 0 < f.size <= MAX_BYTES for f in self.files
        ):
            raise ValueError("Expected the five public files and no other content")
        return self


@dataclass(frozen=True)
class Observation:
    files: tuple[Asset, ...]
    html_commit: str | None
    data_commit: str | None
    read_only: bool | None
    release_evidence: bool | None


@dataclass(frozen=True)
class Difference:
    name: str
    issue: Issue


@dataclass(frozen=True)
class Check:
    matches: bool
    reasons: tuple[Reason, ...]
    differences: tuple[Difference, ...]


def asset(name: str, data: bytes) -> Asset:
    return Asset(name=name, size=len(data), sha256=sha256(data).hexdigest())


def _commit(value: object) -> str | None:
    return value if isinstance(value, str) and re.fullmatch("[0-9a-f]{40}", value) else None


def observe(site: Path) -> Observation:
    """Read only bounded regular assets. Unknown entries are counted by name, never opened."""
    if site.is_symlink() or not site.is_dir():
        raise ValueError("Choose a local staging directory")
    files = []
    contents = {}
    for path in sorted(site.iterdir()):
        if path.name in FILES and not path.is_symlink() and path.is_file():
            try:
                with path.open("rb") as stream:
                    data = stream.read(MAX_BYTES + 1)
            except OSError:
                pass
            else:
                if len(data) <= MAX_BYTES:
                    contents[path.name] = data
                    files.append(asset(path.name, data))
                    continue
        files.append(Asset(name=path.name, size=None, sha256=None))

    html = contents.get("index.html", b"").decode("utf8", errors="replace")
    markers = re.findall(r'data-commit="([^"]*)"', html)
    try:
        raw = json.loads(contents.get("evidence.json", b""))
    except (ValueError, RecursionError):
        raw = None
    doc = raw if isinstance(raw, dict) else {}
    return Observation(
        tuple(files),
        _commit(markers[0]) if len(markers) == 1 else None,
        _commit(doc.get("commit")),
        doc.get("read_only") if type(doc.get("read_only")) is bool else None,
        doc.get("release_evidence") if type(doc.get("release_evidence")) is bool else None,
    )
