"""Prove blank ZIPs are tied to their registered packet and their assigned role."""

import json
from zipfile import ZipFile

import pytest

from rule_replay.holdout import offline, packet


@pytest.fixture
def registered(engine, tmp_path):
    def matcher(items, known):
        return [packet.Match(case_id=x.case.id, other="R10", cosine=0.9) for x in items]

    with engine.begin() as conn:
        data = packet.build(conn, packet.generate(222), matcher)
        key = packet.register(conn, data)
    packet.write(tmp_path / "packet.json", data.model_dump(mode="json"))
    packet.write(
        tmp_path / "a.json",
        {"draft": key, "reviewer": "private-user", "votes": {"note": "private-note"}},
    )
    return data, key


def test_only_blank_forms_are_published(engine, tmp_path, registered):
    data, key = registered
    with engine.connect() as conn:
        files = offline.publish(conn, tmp_path)
        with pytest.raises(FileExistsError):
            offline.publish(conn, tmp_path)
    for seat in "ab":
        name = "Rule-Replay-" + seat.upper()
        with ZipFile(files / (name + ".zip")) as archive:
            assert archive.namelist() == [name + ".html"]
            html = archive.read(name + ".html").decode()
        assert "private-user" not in html and "private-note" not in html
        payload = json.loads(html.split('type="application/json">')[1].split("</script>")[0])
        assert set(payload) == {"draft", "seat", "policies", "cases"}
        assert payload["seat"] == seat and payload["draft"] == key
        assert [x["id"] for x in payload["cases"]] == [row.case.id for row in data.inputs]
        assert all(
            set(x) == {"id", "title", "question", "times", "neighbor", "comparison_dates"}
            for x in payload["cases"]
        )
        assert len(payload["policies"]) == 2


def test_modified_packet_rejected(engine, registered, tmp_path):
    data, _ = registered
    (tmp_path / "packet.json").write_text(
        data.model_copy(update={"matches": []}).model_dump_json()
    )
    with engine.connect() as conn, pytest.raises(ValueError, match="Packet changed"):
        offline.publish(conn, tmp_path)
    assert not (tmp_path / "offline").exists()


def test_html_escape_and_seats():
    with pytest.raises(ValueError):
        offline.render({}, "arbiter")
    html = offline.render({"x": "</script><script>alert(1)</script>"}, "b")
    assert "</script><script>alert" not in html
    assert r"\u003c/script>" in html
