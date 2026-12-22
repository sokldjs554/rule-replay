from dataclasses import replace

from parity import check_build, compare_assets

from rule_replay.showcase.inputs import FILES, Check, Difference, Manifest, Observation, asset


def test_duplicate_and_equal_length_change():
    expected = tuple(asset(name, b"version=1") for name in FILES)
    observed = (
        asset("demo.css", b"body{}"),
        *expected[1:],
        asset("app.js", b"version=2"),
    )
    differences = (Difference("app.js", "changed"), Difference("demo.css", "duplicate"))
    assert compare_assets(expected, observed) == differences
    assert compare_assets(expected, observed[::-1]) == differences


def test_mixed_commit_and_missing_flags():
    files = tuple(asset(name, name.encode()) for name in FILES)
    commit = "fa" * 20
    older = commit[:-1] + "b"
    expected = Manifest(commit=commit, files=files)
    actual = Observation(files, older, older, None, None)

    assert check_build(expected, actual) == Check(
        False, ("html_commit", "data_commit", "mode"), ()
    )
    corrected = replace(actual, html_commit=commit, data_commit=commit)
    assert check_build(expected, corrected) == Check(False, ("mode",), ())
