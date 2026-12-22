"""Renningenieur: Rennen sammeln, auswerten, Seite schreiben und Fenster zum Auswählen."""

from __future__ import annotations

import json
import re
import shutil
import sys
import time

import pytest
from fake_recording import record

from boxenfunk.engineer import bericht, lesen


@pytest.fixture(scope="module")
def recording(tmp_path_factory):
    return record(tmp_path_factory.mktemp("aufnahme"))


@pytest.fixture(scope="module")
def race(recording):
    return lesen.collect(lesen.states([recording])).best_race()


def _data(html: str) -> dict:
    return json.loads(re.search(r"^const D=(.*);$", html, re.M)[1])


def test_race_is_collected(race):
    # 70 Minuten, 122,6 s pro Runde, Stopp von 30 s etwa alle 13 Runden
    assert 30 <= len(race.laps) <= 35
    assert len(race.stops) == 2
    assert all(25 <= s.stand <= 33 for s in race.stops)
    assert [x.no for x in race.laps] == list(range(1, len(race.laps) + 1))
    assert race.level_kind == "energy"


def test_report_numbers(race):
    d = bericht.build(race)
    assert [s["nr"] for s in d["stints"]] == [1, 2, 3]
    assert sum(s["laps"] for s in d["stints"]) == len(d["laps"])
    done = [s for s in d["stints"] if s["stop"]]
    # Der erste Stint beginnt mitten auf der Strecke, seine erste Runde ist deshalb kürzer
    assert done[1]["per"] == pytest.approx(0.07, abs=0.001)
    assert done[0]["per"] == pytest.approx(0.066, abs=0.001)
    assert d["stints"][-1]["t1"] is None and not d["finished"]
    assert d["plans"] and all(len(p["order"]) == p["stops"] for p in d["plans"])
    # Runden der Variante reichen bis zum Rennende
    left = (d["end"] - d["now"]) / d["typical"]
    assert sum(d["plans"][0]["laps"]) == pytest.approx(left, abs=4)


def test_page_is_self_contained_and_escapes_names(race):
    d = bericht.build(race)
    d["drivers"] = ["</script><script>alert(1)</script>"]
    html = bericht.render(d)
    assert "</script><script>" not in html
    assert _data(html)["drivers"] == d["drivers"]
    assert "default-src 'none'" in html
    assert not re.search(r"(src|href)=[\"']https?:", html)
    assert "/*DATEN*/null" not in html and "/*SCHRIFT*/" not in html


def test_find_groups_parts_newest_first(tmp_path):
    for n in (
        "LMU_2026-11-15_10-00-43_teil02",
        "LMU_2026-11-15_10-00-43_teil01",
        "LMU_2026-11-15_10-00-43_teil10",
        "iRacing_2026-11-16_20-00-00_teil01",
        "irgendwas",
    ):
        (tmp_path / f"{n}.jsonl.gz").write_bytes(b"x")
    found = lesen.find([tmp_path, tmp_path / "fehlt"])
    assert [r.label.split(" · ")[1] for r in found] == ["iRacing", "LMU"]
    parts = [re.search(r"teil(\d+)", f.name)[1] for f in found[1].files]
    assert parts == ["01", "02", "10"]


def test_cli_reports_progress_and_errors(recording, tmp_path):
    out = tmp_path / "seite.html"
    assert lesen.run_cli([str(recording)], str(out)) == 0
    status = tmp_path / "seite.html.status"
    assert status.read_text(encoding="utf-8") == "fertig"
    assert _data(out.read_text(encoding="utf-8"))["sim"] == "LMU"
    short = record(tmp_path / "kurz", minutes=2)
    assert lesen.run_cli([str(short)], str(tmp_path / "x.html")) == 1
    assert "kein Rennen" in (tmp_path / "x.html.status").read_text(encoding="utf-8")


# --- Fenster --------------------------------------------------------------------


@pytest.fixture
def ctl(tmp_path):
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication
    from test_overlays import FakeSource

    from boxenfunk.overlay.controller import Controller

    app = QApplication.instance() or QApplication([])
    c = Controller(FakeSource(), tmp_path / "cfg.json", tmp_path / "logos")
    c.recording_folders = lambda: [tmp_path / "aufnahmen"]
    yield c
    c.close()
    app.processEvents()


def test_button_opens_dialog_without_recordings(ctl):
    assert ctl.engineer_btn.isEnabled()
    ctl.engineer_btn.click()
    dlg = ctl.engineer_dialog
    assert dlg.isVisible() and not dlg.go.isEnabled()
    assert "Noch keine Aufnahme" in dlg.message.text()


def test_dialog_analyses_recording_in_own_process(ctl, recording, tmp_path):
    from PySide6.QtWidgets import QApplication

    folder = tmp_path / "aufnahmen"
    folder.mkdir()
    shutil.copy(recording, folder)
    ctl.open_engineer()
    dlg = ctl.engineer_dialog
    opened = []
    dlg.open_url = opened.append
    assert dlg.list.count() == 1
    dlg.start()
    assert dlg.proc is not None and not dlg.go.isEnabled()
    end = time.monotonic() + 60
    while not opened and dlg.timer.isActive() and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.02)
    assert len(opened) == 1, dlg.message.text()
    assert opened[0].toLocalFile().endswith(".html")
    assert not list(folder.glob("*.status")) and dlg.go.isEnabled()


@pytest.mark.mit_fehler
def test_dialog_shows_why_it_failed(ctl, tmp_path):
    from PySide6.QtWidgets import QApplication

    folder = tmp_path / "aufnahmen"
    folder.mkdir()
    (folder / "LMU_2026-11-15_10-00-43_teil01.jsonl.gz").write_bytes(b"kaputt")
    ctl.open_engineer()
    dlg = ctl.engineer_dialog
    dlg.start()
    end = time.monotonic() + 60
    while dlg.timer.isActive() and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.02)
    assert dlg.proc is None and dlg.go.isEnabled()
    assert dlg.message.text() and "Fertig" not in dlg.message.text()


def test_dialog_live_race(ctl, recording):
    for st in lesen.states([recording]):
        ctl.engineer.update(st)
        ctl.state = st
    ctl.open_engineer()
    dlg = ctl.engineer_dialog
    opened = []
    dlg.open_url = opened.append
    assert dlg.list.item(0).text().startswith("● Laufendes Rennen")
    dlg.start()
    with open(opened[0].toLocalFile(), encoding="utf-8") as f:
        assert _data(f.read())["live"] is True


def test_command_for_frozen_exe(monkeypatch, tmp_path):
    from boxenfunk.app import parse_args
    from boxenfunk.overlay.renningenieur import command

    team = {"id": "-x|1", "team": "--Team"}
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    cmd = command([tmp_path / "a", tmp_path / "b"], tmp_path / "z.html", team)
    args = parse_args(cmd[1:])  # Namen, die mit „-“ beginnen, dürfen nicht stören
    assert (args.teamauto, args.teamname) == ("-x|1", "--Team")
    assert len(args.auswerten) == 2 and args.ausgabe.endswith("z.html")
