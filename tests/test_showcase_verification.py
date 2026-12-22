"""Test the build boundary and CLI, including failures outside the lab fixtures."""

import json
import sys
from dataclasses import asdict
from shutil import copytree

import pytest

from rule_replay.showcase import __main__ as cli
from rule_replay.showcase import build
from rule_replay.showcase.inputs import FILES, MAX_BYTES, Check, Difference, Manifest, asset


@pytest.fixture(scope="module")
def reference(tmp_path_factory):
    directory = tmp_path_factory.mktemp("verified") / "build"
    return build.build(directory), directory / "site"


def test_independent_rebuild_does_not_trust_replaced_inventory(reference, tmp_path):
    original, source = reference
    site = copytree(source, tmp_path / "site")
    css = site / "demo.css"
    css.write_bytes(b" " + css.read_bytes()[1:])
    # Replace the local manifest so it agrees with the changed site.
    altered = Manifest(
        commit=original.commit, files=tuple(asset(n, (site / n).read_bytes()) for n in FILES)
    )
    assert original.files != altered.files
    inventory = tmp_path / "manifest.json"
    inventory.write_text(altered.model_dump_json())
    manifest, result = build.verify_site(site)
    assert manifest == original
    assert result == Check(False, ("files",), (Difference("demo.css", "changed"),))
    assert inventory.read_text() == altered.model_dump_json()
    assert asset("demo.css", css.read_bytes()) in altered.files


@pytest.fixture
def staged(reference, tmp_path, monkeypatch):
    expected, source = reference
    payload = {name: (source / name).read_bytes() for name in FILES}
    monkeypatch.setattr(build, "_render", lambda: (expected, payload))
    return expected, copytree(source, tmp_path / "candidate"), payload


def verify(monkeypatch, site):
    monkeypatch.setattr(sys, "argv", ["showcase", "--verify", str(site)])
    return cli.main()


def test_cli_clean_and_combined_failure(staged, monkeypatch, capsys):
    expected, site, _ = staged
    assert verify(monkeypatch, site) == 0
    assert json.loads(capsys.readouterr().out) == dict(
        commit=expected.commit, matches=True, reasons=[], differences=[]
    )
    path = site / "evidence.json"
    data = json.loads(path.read_bytes())
    data.update(read_only=1, release_evidence=True, commit=expected.commit[:7])
    path.write_text(json.dumps(data))
    (site / "debug.txt").write_text("MUST_NOT_BE_READ")
    assert verify(monkeypatch, site) == 1
    stdout = capsys.readouterr().out
    assert "MUST_NOT_BE_READ" not in stdout
    assert json.loads(stdout) == dict(
        commit=expected.commit,
        matches=False,
        reasons=["files", "data_commit", "mode"],
        differences=[
            {"name": "debug.txt", "issue": "extra"},
            {"name": "evidence.json", "issue": "changed"},
        ],
    )


@pytest.mark.parametrize("name", FILES)
def test_each_file_checked_before_site_becomes_available(staged, tmp_path, name):
    _, _, payload = staged
    payload[name] += b" "
    target = tmp_path / "export"
    with pytest.raises(ValueError, match="불일치"):
        build.build(target)
    assert not (target / "site").exists()
    assert not (target / "manifest.json").exists()


def test_server_does_not_start_on_mismatch(staged, monkeypatch, capsys):
    _, _, payload = staged
    payload["app.js"] += b" "
    monkeypatch.setattr(cli, "ThreadingHTTPServer", lambda *args: pytest.fail("server started"))
    monkeypatch.setattr(sys, "argv", ["showcase", "--serve", "3192"])
    assert cli.main() == 2
    assert "불일치" in capsys.readouterr().err


def test_observation_change_of_revision_fails_closed(staged, monkeypatch, capsys):
    expected, site, _ = staged
    monkeypatch.setattr(build, "revision", lambda: expected.commit[::-1] + "0")
    assert verify(monkeypatch, site) == 2
    out = capsys.readouterr()
    assert not out.out and "커밋이 변경" in out.err


@pytest.mark.parametrize("bad", ["missing", "file", "link"])
def test_invalid_site_does_not_report_a_pass(staged, tmp_path, monkeypatch, capsys, bad):
    _, site, _ = staged
    path = tmp_path / "invalid"
    if bad == "file":
        path.write_text("not a directory")
    elif bad == "link":
        path.symlink_to(site, target_is_directory=True)
    assert verify(monkeypatch, path) == 2
    assert capsys.readouterr().out == ""


def test_unreadable_and_invalid_markers_produce_all_reasons(staged):
    _, site, _ = staged
    (site / "index.html").write_bytes(b"missing marker")
    (site / "evidence.json").write_bytes(b"[" * (MAX_BYTES + 1))
    _, result = build.verify_site(site)
    assert asdict(result) == dict(
        matches=False,
        reasons=("files", "html_commit", "data_commit", "mode"),
        differences=(
            {"name": "evidence.json", "issue": "unreadable"},
            {"name": "index.html", "issue": "changed"},
        ),
    )
