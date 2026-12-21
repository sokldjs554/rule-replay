"""Public examples for the two lab functions. All file names are logical inventory entries."""

from dataclasses import replace

import pytest
from parity import check_build, compare_assets

from rule_replay.showcase.inputs import (
    FILES,
    Asset,
    Check,
    Difference,
    Manifest,
    Observation,
    asset,
)

SHA = "ab" * 20
OTHER = SHA[:-1] + "0"
BASE = tuple(asset(name, b"reference bytes") for name in FILES)
EXPECTED = Manifest(commit=SHA, files=BASE)
CLEAN = Observation(BASE, SHA, SHA, True, False)


@pytest.mark.parametrize("files", [BASE, BASE[::-1], BASE[2:] + BASE[:2]])
def test_assets_ignore_order(files):
    assert compare_assets(BASE, files) == ()


@pytest.mark.parametrize("original", BASE)
@pytest.mark.parametrize(
    "mode", ["missing", "unreadable", "size", "content", "duplicate", "conflict"]
)
def test_assets_detect_each_kind(original, mode):
    files = tuple(f for f in BASE if f != original)
    name = original.name
    changed = asset(name, b"reference byteS")
    assert changed.size == original.size and changed.sha256 != original.sha256
    variants = {
        "missing": ((), "missing"),
        "unreadable": ((Asset(name=name, size=None, sha256=None),), "unreadable"),
        "size": ((original.model_copy(update={"size": original.size + 1}),), "changed"),
        "content": ((changed,), "changed"),
        "duplicate": ((original, original), "duplicate"),
        "conflict": ((changed, original, changed), "duplicate"),
    }
    additions, issue = variants[mode]
    assert compare_assets(BASE, files + additions) == (Difference(name, issue),)


@pytest.mark.parametrize(
    "name",
    [
        ".env",
        "app.js.map",
        "APP.JS",
        "assets",
        "index.html.bak",
        "manifest.json",
        "logs/test.txt",
        "설정.json",
    ],
)
def test_assets_unlisted_items(name):
    opaque = Asset(name=name, size=None, sha256=None)
    assert compare_assets(BASE, BASE + (opaque,)) == (Difference(name, "extra"),)
    assert compare_assets(BASE, BASE + (opaque, opaque)) == (Difference(name, "duplicate"),)


def test_assets_many_changes_one_per_name():
    candidate = (
        BASE[3],
        BASE[3],
        asset("demo.css", b"v2"),
        asset("zz", b"?"),
        BASE[4],
        Asset(name="app.js", size=None, sha256=None),
    )
    expected = (
        Difference("app.js", "unreadable"),
        Difference("demo.css", "changed"),
        Difference("evidence.json", "missing"),
        Difference("index.html", "duplicate"),
        Difference("zz", "extra"),
    )
    assert compare_assets(BASE, candidate) == compare_assets(BASE, candidate[::-1]) == expected


def test_assets_empty_candidate():
    assert compare_assets(BASE, ()) == tuple(Difference(name, "missing") for name in FILES)


@pytest.mark.parametrize(
    ("expected", "actual"),
    [
        (None, BASE),
        (BASE, None),
        (list(BASE), BASE),
        (BASE, list(BASE)),
        (BASE, ("app.js",)),
        (({},), BASE),
    ],
)
def test_assets_type_checks(expected, actual):
    with pytest.raises(ValueError):
        compare_assets(expected, actual)


def test_check_clean():
    assert check_build(EXPECTED, replace(CLEAN, files=BASE[::-1])) == Check(True, (), ())


@pytest.mark.parametrize("html", [SHA, OTHER, None])
@pytest.mark.parametrize("data", [SHA, OTHER, None])
def test_check_both_markers_against_trusted_commit(html, data):
    cases = {
        (SHA, SHA): (),
        (SHA, OTHER): ("data_commit",),
        (SHA, None): ("data_commit",),
        (OTHER, SHA): ("html_commit",),
        (None, SHA): ("html_commit",),
        (OTHER, OTHER): ("html_commit", "data_commit"),
        (None, None): ("html_commit", "data_commit"),
        (OTHER, None): ("html_commit", "data_commit"),
        (None, OTHER): ("html_commit", "data_commit"),
    }
    reasons = cases[html, data]
    assert check_build(EXPECTED, replace(CLEAN, html_commit=html, data_commit=data)) == Check(
        not reasons, reasons, ()
    )


@pytest.mark.parametrize(
    ("read_only", "release_evidence"),
    [
        (False, False),
        (None, False),
        (True, None),
        (True, True),
        (False, True),
        (None, None),
        (1, False),
        (True, 0),
        ("true", False),
        (True, "false"),
    ],
)
def test_check_strict_flags(read_only, release_evidence):
    candidate = replace(CLEAN, read_only=read_only, release_evidence=release_evidence)
    assert check_build(EXPECTED, candidate) == Check(False, ("mode",), ())


def test_check_all_reasons_at_once():
    candidate = Observation(BASE[1:] + (asset("notes", b"demo"),), None, OTHER, False, True)
    assert check_build(EXPECTED, candidate) == Check(
        False,
        ("files", "html_commit", "data_commit", "mode"),
        (Difference("app.js", "missing"), Difference("notes", "extra")),
    )


def test_check_file_change_alone_blocks():
    candidate = replace(CLEAN, files=BASE + (BASE[4],))
    assert check_build(EXPECTED, candidate) == Check(
        False, ("files",), (Difference("mark.svg", "duplicate"),)
    )


@pytest.mark.parametrize(
    ("expected", "actual"),
    [(None, CLEAN), (EXPECTED, None), (BASE, CLEAN), (EXPECTED, {}), (CLEAN, EXPECTED)],
)
def test_check_input_types(expected, actual):
    with pytest.raises(ValueError):
        check_build(expected, actual)
