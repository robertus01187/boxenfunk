"""Was im Alltag schiefgehen kann: kein Spiel, kaputte Datei, fehlender Monitor, Doppelstart."""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QRect
from test_overlays import FakeSource

from boxenfunk.adapters.iracing.sdk import IRacingSource, SimStatusProbe, make_overlay_irsdk
from boxenfunk.adapters.lmu.translate import _energy
from boxenfunk.adapters.sources import AutoLiveSource, IRacingLiveSource
from boxenfunk.core.teamcar import TeamCar
from boxenfunk.core.tracker import SessionTracker
from boxenfunk.model.race_state import CarState, Phase, RaceState, SessionKind
from boxenfunk.overlay import einzelstart, protokoll
from boxenfunk.overlay.controller import Controller, load_config, on_screen, save_config


def _state(cars, player=None, kind=SessionKind.RENNEN, sim="LMU", spectating=False) -> RaceState:
    return RaceState(
        sim=sim,
        wall_time=0.0,
        session_kind=kind,
        session_no=1,
        session_time=100.0,
        session_end=3600.0,
        max_laps=None,
        phase=Phase.GRUEN,
        track="Test",
        track_length=5000.0,
        cars=cars,
        player_id=player,
        spectating=spectating,
    )


def _mk(cid: str, laps=5, dist=100.0, team="T", me=False) -> CarState:
    c = CarState(cid, f"F{cid}", cid, team, "M", "m", "GT3", int(cid), laps=laps)
    c.lap_dist, c.is_player, c.est_lap_time = dist, me, 100.0
    return c


# -- iRacing läuft nicht: das Fenster darf nicht hängen --


def test_iracing_check_never_blocks_the_window():
    release = threading.Event()

    def slow() -> bytes:  # so verhält sich eine Abfrage, auf die niemand antwortet
        release.wait(5)
        return b"running:0"

    src = IRacingLiveSource(IRacingSource(make_overlay_irsdk(SimStatusProbe(slow)), retry_s=0))
    t0 = time.monotonic()
    for _ in range(20):
        assert src.poll() is None
    assert time.monotonic() - t0 < 0.5
    release.set()


def test_iracing_probe_reports_running_and_stopped():
    answer = [b"running:1"]

    def fetch() -> bytes:
        if not answer:
            raise OSError("zu")
        return answer[0]

    p = SimStatusProbe(fetch)
    p.running()
    p._thread.join(2)
    assert p.running() is True
    answer.clear()
    p._thread.join(2)
    p.running()
    p._thread.join(2)
    assert p.running() is False


# -- Fehler einzelner Teile --


@pytest.mark.mit_fehler
def test_reading_error_is_shown_and_logged_once(caplog):
    class Broken:
        status = ""

        def poll(self):
            raise ValueError("Speicher anders")

    class Off:
        status = "Warte"

        def poll(self):
            return None

    src = AutoLiveSource(Broken(), Off())
    for _ in range(3):
        assert src.poll() is None
    assert "Speicher anders" in src.status and "LMU" in src.status
    assert len([r for r in caplog.records if r.levelno >= logging.ERROR]) == 1


@pytest.mark.mit_fehler
def test_one_broken_widget_does_not_stop_the_others(qtbot, tmp_path: Path, caplog):
    c = Controller(FakeSource(), tmp_path / "cfg.json", tmp_path / "logos")
    qtbot.addWidget(c.window)

    def boom(*_a):
        raise RuntimeError("kaputt")

    c._overlay("standings").set_data = boom
    c._overlay("relative").paint_overlay = boom
    for _ in range(3):
        c.tick()
    assert c._overlay("delta").state is not None
    assert c._overlay("inputs").isVisible()
    c._overlay("relative").grab()
    c._overlay("relative").grab()
    msgs = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert sum("Standings" in m for m in msgs) == 1
    assert sum("Relative" in m for m in msgs) == 1
    c.close()


# -- Einstellungsdatei --


@pytest.mark.mit_fehler
def test_broken_settings_file_falls_back_to_backup(tmp_path: Path):
    p = tmp_path / "prototyp.json"
    save_config(p, {"style": "design_2"})
    assert load_config(p) == {"style": "design_2"}  # legt die Sicherung an
    p.write_text('{"style": "des', encoding="utf-8")
    assert load_config(p) == {"style": "design_2"}
    assert (tmp_path / "prototyp.kaputt.json").exists()
    p.write_text("[1, 2]", encoding="utf-8")  # gültig, aber keine Einstellungen
    assert load_config(p) == {"style": "design_2"}
    assert not list(tmp_path.glob("*.neu"))


# -- Monitor weg --


def test_widget_is_pulled_back_onto_a_screen():
    screen = QRect(0, 0, 1920, 1040)
    second = QRect(1920, 0, 1920, 1040)
    r = QRect(2500, 300, 400, 200)
    assert on_screen(r, [screen, second]) == QPoint(2500, 300)
    assert on_screen(r, [screen]) == QPoint(1520, 300)
    assert on_screen(QRect(-50, 10, 400, 200), [screen]) == QPoint(-50, 10)  # bewusst angeschnitten
    assert on_screen(QRect(-5000, -5000, 400, 200), [screen]) == QPoint(0, 0)


def test_far_position_is_remembered_and_reset_works(qtbot, tmp_path: Path):
    cfg = tmp_path / "cfg.json"
    c = Controller(FakeSource(), cfg, tmp_path / "logos")
    qtbot.addWidget(c.window)
    pr = c.profile("lmu", "rennen")
    pr["positionen"]["delta"] = [9000, 9000]
    c._apply_preset("rennen", "lmu")
    d = c._overlay("delta")
    assert d.x() < 9000 and d.y() < 9000
    c._save()
    saved = json.loads(cfg.read_text(encoding="utf-8"))["spiele"]["lmu"]["presets"]["rennen"]
    assert saved["positionen"]["delta"] == [9000, 9000]  # zweiter Monitor kommt wieder
    d.move(50, 60)
    c._save()
    saved = json.loads(cfg.read_text(encoding="utf-8"))["spiele"]["lmu"]["presets"]["rennen"]
    assert saved["positionen"]["delta"] == [50, 60]
    d.set_scale(2.0)
    c.reset_positions()
    assert d.scale == 1.0 and (d.x(), d.y()) != (50, 60)
    c.close()


# -- Nur einmal laufen --


def test_second_start_finds_the_first(qtbot):
    name = f"Boxenfunk-Test-{uuid.uuid4().hex[:8]}"
    first = einzelstart.SingleInstance(name)
    assert first.other_is_running() is False
    assert first.listen()
    asked = []
    first.show_requested.connect(lambda: asked.append(1))
    code = (
        "import sys;from PySide6.QtCore import QCoreApplication;"
        "from boxenfunk.overlay.einzelstart import SingleInstance;"
        "a=QCoreApplication([]);"
        "sys.exit(7 if SingleInstance(sys.argv[1]).other_is_running(sys.argv[2]=='1') else 3)"
    )
    for show, expect in (("0", 0), ("1", 1)):
        p = subprocess.Popen([sys.executable, "-c", code, name, show])
        qtbot.waitUntil(lambda p=p: p.poll() is not None, timeout=20000)
        assert p.returncode == 7
        assert len(asked) == expect
    first.close()


def test_log_file_is_written(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    root = logging.getLogger("boxenfunk")
    before = list(root.handlers)
    path = protokoll.setup(tmp_path)
    try:
        assert "Start Boxenfunk" in path.read_text(encoding="utf-8")
    finally:
        for h in root.handlers[:]:
            if h not in before:
                root.removeHandler(h)
                h.close()


# -- Werte --


def test_cars_without_virtual_energy_show_none():
    assert _energy(0.0, "LMP2") is None
    assert _energy(0.0, "Hyper") == 0.0 and _energy(0.0, "GT3") == 0.0
    assert _energy(0.4, "LMP2") == 0.4 and _energy(None, "GT3") is None


def test_relative_marks_lapped_cars_only_in_the_race():
    for kind, want in ((SessionKind.RENNEN, 2), (SessionKind.TRAINING, 0)):
        st = _state([_mk("1", laps=7, dist=200), _mk("2", me=True)], "2", kind)
        rows = SessionTracker().relative(st)
        assert next(e for e in rows if e.car.car_id == "1").lap_diff == want


def test_team_car_belongs_to_its_game():
    tc = TeamCar()
    tc.apply(_state([_mk("4", team="", me=True)], "4", sim="iRacing"))
    assert tc.to_cfg() == {"id": "4", "team": "", "sim": "iRacing"}
    st = tc.apply(_state([_mk("4", team="Andere")], None, sim="LMU"))
    assert st.player_id is None and not st.spectating


def test_manual_choice_works_when_the_game_knows_my_car():
    tc = TeamCar({"id": "1", "team": "T"})
    tc.manual = "2"
    st = tc.apply(_state([_mk("1", me=True), _mk("2")], "1", sim="iRacing", spectating=True))
    assert st.player_id == "2" and not st.cars[0].is_player
    st = tc.apply(_state([_mk("1", me=True), _mk("2")], "1", sim="iRacing"))
    assert st.player_id == "1"  # selbst fahren geht vor
