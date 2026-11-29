"""Overlays zeichnen sich ohne Fehler, mit und ohne Daten, gesperrt und im Verschiebe-Modus."""

from __future__ import annotations

from pathlib import Path

from fake_lmu import FakeLmu

from boxenfunk.adapters.lmu.translate import to_race_state
from boxenfunk.core.tracker import SessionTracker
from boxenfunk.overlay.controller import Controller
from boxenfunk.overlay.widgets import ALL_OVERLAYS
from boxenfunk.recorder.snapshot import snapshot


class FakeSource:
    def __init__(self) -> None:
        self.fake = FakeLmu()
        self.t = 0.0
        self.status = "Test"

    def poll_inputs(self, pl):
        return False

    def poll(self):
        self.fake.tick(0.5)
        self.t += 0.5
        snap = snapshot(self.fake.data)
        snap["t"] = self.t
        return to_race_state(snap)


def test_overlays_paint(qtbot):
    src = FakeSource()
    tr = SessionTracker()
    for _ in range(600):
        st = src.poll()
        tr.update(st)
    for cls in ALL_OVERLAYS:
        o = cls()
        qtbot.addWidget(o)
        assert not o.grab().isNull()  # ohne Daten
        o.set_data(st, tr)
        assert o.width() > 50 and o.height() > 30
        assert not o.grab().isNull()
        o.set_locked(False)
        assert not o.grab().isNull()


def test_controller_runs_and_saves_positions(qtbot, tmp_path: Path):
    cfg = tmp_path / "cfg.json"
    ctl = Controller(FakeSource(), cfg, tmp_path / "logos")
    qtbot.addWidget(ctl.window)
    ctl.show()
    for _ in range(5):
        ctl.tick()
    assert ctl.has_data
    # Neue Widgets (Wetter, Sektoren) sind erst aus, bis man sie einschaltet
    assert all(o.isVisible() == o.default_on for o in ctl.overlays)
    ctl.overlays[0].move(123, 45)
    ctl._toggle("delta", False)
    assert not ctl.overlays[2].isVisible()
    ctl._set_classes("meine")
    assert ctl.overlays[0].only_my_class
    assert len(ctl.overlays[0]._blocks) == 1
    ctl.close()
    ctl2 = Controller(FakeSource(), cfg, tmp_path / "logos")
    qtbot.addWidget(ctl2.window)
    assert ctl2.overlays[0].pos().toTuple() == (123, 45)
    assert ctl2.enabled["delta"] is False
    assert ctl2.overlays[0].only_my_class
    ctl2.close()


def test_recording_button_writes_files(qtbot, tmp_path: Path):
    import time

    from boxenfunk.recorder import recorder
    from boxenfunk.recorder.files import recording_files

    class Moving(FakeLmu):
        def update(self) -> bool:
            self.tick(0.2)
            return True

    def factory(folder, log):
        return recorder.Recorder(Moving(), folder, hz=50, log=log)

    rec_dir = tmp_path / "Boxenfunk-Aufnahmen"
    ctl = Controller(
        FakeSource(),
        tmp_path / "cfg.json",
        tmp_path / "logos",
        recorder_factory=factory,
        rec_dir=rec_dir,
    )
    qtbot.addWidget(ctl.window)
    ctl.rec_btn.setChecked(True)
    assert ctl.recording.running
    time.sleep(0.5)
    ctl.tick()
    assert "Messpunkte" in ctl.rec_label.text()
    ctl.rec_btn.setChecked(False)
    assert not ctl.recording.running
    assert "gespeichert" in ctl.rec_label.text()
    assert len(recording_files(rec_dir)) == 1
    ctl.close()


def test_resize_is_saved_per_widget(qtbot, tmp_path: Path):
    cfg = tmp_path / "cfg.json"
    ctl = Controller(FakeSource(), cfg, tmp_path / "logos")
    qtbot.addWidget(ctl.window)
    flags = next(o for o in ctl.overlays if o.key == "flaggen")
    w0 = flags.width()
    flags.set_scale(1.5)
    assert flags.width() > w0
    ctl._save()
    ctl.close()
    ctl2 = Controller(FakeSource(), cfg, tmp_path / "logos")
    qtbot.addWidget(ctl2.window)
    assert next(o for o in ctl2.overlays if o.key == "flaggen").scale == 1.5
    assert next(o for o in ctl2.overlays if o.key == "delta").scale == 1.0
    ctl2.close()


def test_stretch_is_saved_and_respects_min_size(qtbot, tmp_path: Path):
    cfg = tmp_path / "cfg.json"
    ctl = Controller(FakeSource(), cfg, tmp_path / "logos")
    qtbot.addWidget(ctl.window)
    inputs = next(o for o in ctl.overlays if o.key == "inputs")
    w0, h0 = inputs.width(), inputs.height()
    inputs.set_stretch(1.5, 1.4)
    assert inputs.width() > w0 and inputs.height() > h0
    inputs.set_stretch(0.1, 0.1)  # kleiner als erlaubt: bleibt bei der Mindestgröße
    mw, mh = inputs.min_size()
    assert inputs.width() == int(mw) and inputs.height() == int(mh)
    inputs.set_stretch(1.5, 1.4)
    flags = next(o for o in ctl.overlays if o.key == "flaggen")
    flags.set_stretch(1.3, 2.0)
    assert flags.stretch_h == 1.0  # Flaggen nur in die Breite
    ctl._save()
    ctl.close()
    ctl2 = Controller(FakeSource(), cfg, tmp_path / "logos")
    qtbot.addWidget(ctl2.window)
    inputs2 = next(o for o in ctl2.overlays if o.key == "inputs")
    assert (inputs2.stretch_w, inputs2.stretch_h) == (1.5, 1.4)
    assert any(o.key == "reifen" for o in ctl2.overlays)
    ctl2.close()


def test_overlays_paint_at_min_and_large_size(qtbot):
    src = FakeSource()
    tr = SessionTracker()
    for _ in range(300):
        st = src.poll()
        tr.update(st)
    for cls in ALL_OVERLAYS:
        for f in (0.1, 2.0):
            o = cls()
            qtbot.addWidget(o)
            o.set_data(st, tr)
            o.set_stretch(f, f)
            assert not o.grab().isNull()


def test_presets_keep_separate_layouts(qtbot, tmp_path: Path):
    cfg = tmp_path / "cfg.json"
    ctl = Controller(FakeSource(), cfg, tmp_path / "logos")
    qtbot.addWidget(ctl.window)
    delta = next(o for o in ctl.overlays if o.key == "delta")
    ctl._switch_preset("rennen")
    delta.move(111, 222)
    ctl._toggle("reifen", False)
    ctl._switch_preset("zuschauen")
    delta.move(333, 444)
    assert ctl.enabled["reifen"] is True  # eigene Auswahl je Voreinstellung
    ctl._switch_preset("rennen")
    assert (delta.x(), delta.y()) == (111, 222)
    assert ctl.enabled["reifen"] is False
    ctl._save()
    ctl.close()
    ctl2 = Controller(FakeSource(), cfg, tmp_path / "logos")
    qtbot.addWidget(ctl2.window)
    presets = ctl2.cfg["spiele"]["lmu"]["presets"]
    assert presets["zuschauen"]["positionen"]["delta"] == [333, 444]
    ctl2.close()


def test_fuel_calc_matches_template_math():
    """Sprit-Rechner: Fuel at end = BOX-Menge − Bedarf, BOX = Ø-Bedarf auf ganze Liter auf."""
    from boxenfunk.core.views import fuel_calc_view

    src = FakeSource()
    tr = SessionTracker()
    v = None
    for _ in range(2000):
        st = src.poll()
        tr.update(st)
        v = fuel_calc_view(st, tr) or v
    assert v is not None
    assert [r.label for r in v.rows] == ["Ø", "QUALI", "LAST", "-1 LAP"]
    avg = v.rows[0]
    if avg.refuel is not None and v.box is not None:
        assert v.box >= avg.refuel and v.box - avg.refuel < 1.0 + 1e-6
        for r in v.rows:
            if r.refuel and r.fuel_at_end is not None:
                assert abs(r.fuel_at_end - (v.box - r.refuel)) < 1e-6
        # Eine Runde weniger braucht genau einen Ø-Verbrauch weniger
        if avg.refuel > avg.per_lap:
            assert abs(avg.refuel - v.rows[3].refuel - avg.per_lap) < 1e-6


def test_standings_name_shortening():
    from PySide6.QtGui import QFontMetricsF

    from boxenfunk.overlay.base import ov_font
    from boxenfunk.overlay.widgets import fit_name, short_name

    assert short_name("Max Mustermann") == "M. Mustermann"
    assert short_name("Jean Paul Belmondo") == "J. Belmondo"
    assert short_name("Mustermann") == "Mustermann"
    fm = QFontMetricsF(ov_font(15))
    full = fm.horizontalAdvance("Max Mustermann")
    assert fit_name("Max Mustermann", full + 1, fm, "kuerzen") == ("Max Mustermann", False)
    short_w = fm.horizontalAdvance("M. Mustermann")
    assert fit_name("Max Mustermann", short_w + 1, fm, "kuerzen") == ("M. Mustermann", False)
    assert fit_name("Max Mustermann", 20, fm, "kuerzen") == ("M. Mustermann", True)
    assert fit_name("Max Mustermann", short_w + 1, fm, "ausblenden") == ("Max Mustermann", True)


def _mouse(o, kind, x, y, buttons):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    t = {
        "press": QEvent.Type.MouseButtonPress,
        "move": QEvent.Type.MouseMove,
        "release": QEvent.Type.MouseButtonRelease,
    }[kind]
    local = QPointF(x, y)
    glob = QPointF(o.mapToGlobal(local.toPoint()))
    btn = Qt.MouseButton.LeftButton if kind != "move" else Qt.MouseButton.NoButton
    held = Qt.MouseButton.LeftButton if buttons else Qt.MouseButton.NoButton
    ev = QMouseEvent(t, local, glob, btn, held, Qt.KeyboardModifier.NoModifier)
    {"press": o.mousePressEvent, "move": o.mouseMoveEvent, "release": o.mouseReleaseEvent}[kind](ev)


def test_standings_columns_drag_limits_and_save(qtbot, tmp_path: Path):
    cfg = tmp_path / "cfg.json"
    ctl = Controller(FakeSource(), cfg, tmp_path / "logos")
    qtbot.addWidget(ctl.window)
    ctl.show()
    for _ in range(5):
        ctl.tick()
    st = ctl.overlays[0]
    # Bleistift nur im Verschiebe-Modus
    ctl.move_btn.setChecked(True)
    r = st._pencil_rect()
    _mouse(st, "press", r.center().x(), r.center().y(), True)
    assert st.col_edit
    # Rechte Kante der Namen-Spalte um 60 Pixel nach rechts ziehen
    x = dict(st._boundaries())["name"]
    w0 = st.col_width("name")
    width0 = st.width()
    _mouse(st, "press", x, st.height() / 2, True)
    _mouse(st, "move", x + 60, st.height() / 2, True)
    _mouse(st, "release", x + 60, st.height() / 2, False)
    assert abs(st.col_width("name") - (w0 + 60 / st.fs)) < 0.05
    assert st.width() > width0
    # Grenzen: nie schmaler als der Inhalt, nie breiter als das Maximum
    st.set_col_width("gap", 0.1)
    lo, hi = st.col_limits("gap")
    assert st.col_width("gap") == lo and lo > 2.0
    st.set_col_width("gap", 99)
    assert st.col_width("gap") == hi
    ctl.set_widget_opt("standings", "namen", "ausblenden")
    assert not st.grab().isNull()
    # Festsetzen beendet den Spalten-Modus und speichert
    ctl.move_btn.setChecked(False)
    assert not st.col_edit
    ctl.close()
    ctl2 = Controller(FakeSource(), cfg, tmp_path / "logos")
    qtbot.addWidget(ctl2.window)
    st2 = ctl2.overlays[0]
    assert st2.col_width("gap") == hi
    assert abs(st2.col_width("name") - st.col_width("name")) < 0.01
    assert st2.name_mode == "ausblenden"
    ctl2._reset_columns()
    assert st2.col_widths == {} and ctl2.cfg["standings_spalten"] == {}
    ctl2.close()


def test_standings_demo_rows_without_game(qtbot):
    from boxenfunk.overlay.widgets import StandingsOverlay

    o = StandingsOverlay()
    qtbot.addWidget(o)
    o.set_locked(False)  # Verschiebe-Modus ohne Spiel: Beispielzeilen zum Einstellen
    assert o._blocks and o.height() > 100
    o.set_col_edit(True)
    assert not o.grab().isNull()
    o.set_locked(True)
    assert not o._blocks and not o.col_edit
