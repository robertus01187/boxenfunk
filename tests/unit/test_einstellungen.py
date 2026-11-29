"""Einstellungen je Widget: speichern, laden, alte Werte übernehmen, Vorschau, Eigenes Delta."""

from __future__ import annotations

import json
import random
from pathlib import Path

from test_overlays import FakeSource

from boxenfunk.core.delta import DeltaTrace
from boxenfunk.overlay import options
from boxenfunk.overlay.controller import Controller
from boxenfunk.overlay.demo import DemoRace
from boxenfunk.overlay.widgets import ALL_OVERLAYS


def test_options_clean_rejects_nonsense():
    for cls in ALL_OVERLAYS:
        keys = [o.key for o in cls.OPTIONS]
        assert len(keys) == len(set(keys)), cls.key
        junk = {o.key: "quatsch" for o in cls.OPTIONS}
        vals = options.load(cls.OPTIONS, junk)
        d = options.defaults(cls.OPTIONS)
        for o in cls.OPTIONS:
            if o.kind in ("choice", "int", "slider", "float", "color"):
                assert vals[o.key] == d[o.key], (cls.key, o.key)
            if o.kind == "order":
                assert vals[o.key] == [], (cls.key, o.key)
    st = next(c for c in ALL_OVERLAYS if c.key == "standings").OPTIONS
    v = options.load(st, {"top": 999, "unbekannt": 1})
    assert v["top"] == next(o for o in st if o.key == "top").hi
    assert "unbekannt" not in v


def test_setting_is_saved_only_when_changed_and_reloaded(qtbot, tmp_path: Path):
    cfg = tmp_path / "cfg.json"
    ctl = Controller(FakeSource(), cfg, tmp_path / "logos")
    qtbot.addWidget(ctl.window)
    sit = ctl.preset
    ctl.set_widget_opt("delta", "vergleich", "last")
    ctl.set_widget_opt("reifen", "ansicht", "kompakt")

    def saved(game="lmu", s=sit):
        return json.loads(cfg.read_text())["spiele"][game]["presets"][s]["einstellungen"]

    assert saved()["delta"] == {"vergleich": "last"}
    assert saved()["reifen"] == {"ansicht": "kompakt"}
    # andere Situation und anderes Spiel bleiben unberührt
    assert saved(s="training" if sit != "training" else "quali").get("delta", {}) == {}
    assert saved("iracing").get("delta", {}) == {}
    ctl2 = Controller(FakeSource(), cfg, tmp_path / "logos")
    qtbot.addWidget(ctl2.window)
    assert ctl2._overlay("delta").opt("vergleich") == "last"
    ctl2.reset_widget_opts("delta")
    assert saved()["delta"] == {}


def test_settings_per_game_and_situation(qtbot, tmp_path: Path):
    """Wie im Entwurf: je Spiel und Situation eigene Einstellungen und an/aus."""
    cfg = tmp_path / "cfg.json"
    ctl = Controller(FakeSource(), cfg, tmp_path / "logos")
    qtbot.addWidget(ctl.window)
    ctl._switch_preset("rennen", "lmu")
    # Änderung für iRacing/Quali wirkt nicht auf das laufende LMU-Rennen
    ctl.set_widget_opt("delta", "skala", "2.0", "iracing", "quali")
    assert ctl._overlay("delta").opt("skala") == "1.0"
    assert ctl.widget_opts("delta", "iracing", "quali")["skala"] == "2.0"
    ctl.set_shown("delta", False, "iracing", "quali")
    assert ctl.enabled["delta"] is True
    assert ctl.is_shown("delta", "iracing", "quali") is False
    ctl.set_widget_size("delta", scale=1.2, game="iracing", sit="quali")
    assert ctl.widget_size("delta", "iracing", "quali")[0] == 1.2
    # Wechsel dorthin lädt alles
    ctl._switch_preset("quali", "iracing")
    assert ctl._overlay("delta").opt("skala") == "2.0"
    assert ctl.enabled["delta"] is False
    assert ctl._overlay("delta").scale == 1.2
    # Für alle Situationen übernehmen
    ctl.copy_widget_opts("delta", "iracing", "quali")
    assert ctl.widget_opts("delta", "iracing", "training")["skala"] == "2.0"
    assert ctl.widget_opts("delta", "lmu", "training")["skala"] == "1.0"
    # Seitenleiste: Spiel wählen
    ctl._choose_game("lmu")
    assert ctl.game == "lmu" and ctl.game_buttons["lmu"].isChecked()
    assert not ctl.game_buttons["iracing"].isChecked()
    # Garage startet ausgeblendet (wie im Entwurf)
    assert ctl.is_shown("standings", "lmu", "garage") is False


def test_situation_and_game_detection():
    from types import SimpleNamespace as NS

    from boxenfunk.model.race_state import SessionKind
    from boxenfunk.overlay.controller import game_of, situation_of

    base = dict(replay=False, spectating=False, garage=False, session_kind=SessionKind.RENNEN)
    assert situation_of(NS(**base)) == "rennen"
    assert situation_of(NS(**{**base, "garage": True})) == "garage"
    assert situation_of(NS(**{**base, "spectating": True})) == "zuschauen"
    assert situation_of(NS(**{**base, "replay": True, "spectating": True})) == "wiederholung"
    assert situation_of(NS(**{**base, "session_kind": SessionKind.QUALI})) == "quali"
    assert game_of(NS(sim="iRacing")) == "iracing"
    assert game_of(NS(sim="LMU")) == "lmu"


def test_old_settings_from_08_are_taken_over(qtbot, tmp_path: Path):
    cfg = tmp_path / "cfg.json"
    cfg.write_text(
        json.dumps(
            {
                "standings_klassen": "meine",
                "standings_namen": "ausblenden",
                "energie_sicherheitsrunden": 2,
                "energie_nachtanken": False,
            }
        )
    )
    ctl = Controller(FakeSource(), cfg, tmp_path / "logos")
    qtbot.addWidget(ctl.window)
    s = ctl._overlay("standings")
    assert s.opt("klassen") == "meine" and s.only_my_class
    assert s.opt("namen") == "ausblenden"
    e = ctl._overlay("energie")
    assert e.opt("sicherheit") == 2
    assert "refuel" not in e.opt("bausteine")


def test_every_option_paints_with_demo_race(qtbot):
    """Jede Einstellung mit zufälligen Werten: Widget zeichnet ohne Fehler."""
    demo = DemoRace(warmup_laps=2.5)
    rng = random.Random(1)
    for cls in ALL_OVERLAYS:
        o = cls()
        qtbot.addWidget(o)
        for _ in range(12):
            vals = {}
            for opt in cls.OPTIONS:
                if opt.kind == "bool":
                    vals[opt.key] = rng.random() < 0.5
                elif opt.kind == "choice":
                    vals[opt.key] = rng.choice(opt.choices)[0]
                elif opt.kind in ("int", "slider"):
                    vals[opt.key] = rng.randint(int(opt.lo), int(opt.hi))
                elif opt.kind == "float":
                    vals[opt.key] = rng.uniform(opt.lo, opt.hi)
                elif opt.kind == "color":
                    vals[opt.key] = rng.choice([None, "#ff00aa"])
                elif opt.kind == "order":
                    keys = [c[0] for c in opt.choices]
                    rng.shuffle(keys)
                    vals[opt.key] = keys[: rng.randint(0, len(keys))]
            o.set_opts(options.load(cls.OPTIONS, vals))
            for _ in range(3):
                demo.tick(0.4)
                o.set_data(demo.state, demo.tracker)
                assert not o.grab().isNull()


def test_dialogs_have_controls_and_preview(qtbot, tmp_path: Path):
    ctl = Controller(FakeSource(), tmp_path / "cfg.json", tmp_path / "logos")
    qtbot.addWidget(ctl.window)
    for key, (d, tabs) in ctl.widget_dialogs.items():
        o = ctl._overlay(key)
        assert len(tabs.buttons) >= 2, key
        assert set(d.controls) >= {opt.key for opt in o.OPTIONS}, key
        d.show()
        for name in tabs.buttons:
            tabs._click(name)
        for g in ("lmu", "iracing"):
            d.game_seg._click(g)
            for s in d.sit_seg.buttons:
                d.sit_seg._click(s)
                d.step()
        if d.mode_seg is not None:
            for m in ("quali", "animation", "rennen"):
                d.mode_seg._click(m)
        d.sit_seg._click("rennen")
        d.game_seg._click("lmu")
        d.step()
        assert d.pane.pm is not None and not d.pane.pm.isNull(), key
        d.hide()


def test_dialog_changes_only_selected_situation_and_strikes_missing(qtbot, tmp_path: Path):
    ctl = Controller(FakeSource(), tmp_path / "cfg.json", tmp_path / "logos")
    qtbot.addWidget(ctl.window)
    ctl._switch_preset("rennen", "lmu")
    d, _ = ctl.widget_dialogs["energie"]
    d.show()
    d.game_seg._click("iracing")
    d.sit_seg._click("training")
    # VE gibt es in iRacing nicht: „Rechnen mit“ gesperrt, VE-Baustein durchgestrichen
    assert not d.controls["basis"].isEnabled()
    assert "ve" in d.controls["bausteine"].na
    d.controls["ziel"]._click("2")
    assert ctl.widget_opts("energie", "iracing", "training")["ziel"] == "2"
    assert ctl._overlay("energie").opt("ziel") == "1"  # LMU-Rennen läuft weiter wie es war
    d.show_cb.setChecked(False)
    assert not ctl.is_shown("energie", "iracing", "training")
    assert "ausgeblendet" in d._message()
    d.game_seg._click("lmu")
    assert d.controls["basis"].isEnabled()
    assert "ve" not in d.controls["bausteine"].na
    d.controls["_groesse"]._click("L")
    d.sit_seg._click("rennen")
    d.controls["_groesse"]._click("L")
    assert ctl._overlay("energie").scale == 1.2


def test_own_delta_against_last_lap():
    """Gleich schnelle Runde = Delta 0, 1 s langsamere Runde endet bei +1 s."""
    tr = DeltaTrace()
    L = 3000.0  # 100 s pro Runde

    def drive(lap: int, laptime: float, last):
        out = []
        t = 0.0
        while t < laptime - 0.2:
            dist = t / laptime * L
            tr.update(lap, dist, t, L / laptime, lap * 1000 + t, False, last)
            out.append(tr.delta["last"])
            t += 0.2
        return out

    drive(1, 100.0, None)
    drive(2, 100.0, 100.0)
    assert tr.delta["last"] is not None and abs(tr.delta["last"]) < 0.1
    d = drive(3, 101.0, 100.0)
    assert 0.8 < d[-1] < 1.1


def test_chip_board_drag_and_drop(qtbot, tmp_path: Path):
    """Bausteine wie im Entwurf: in die Reihe ziehen, umsortieren, in die Ablage, Doppelklick."""
    from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt
    from PySide6.QtGui import QDropEvent

    from boxenfunk.overlay.einstellungen import CHIP_MIME, ChipBoard

    ctl = Controller(FakeSource(), tmp_path / "cfg.json", tmp_path / "logos")
    qtbot.addWidget(ctl.window)
    d, _ = ctl.widget_dialogs["energie"]
    board = d.controls["bausteine"]
    assert isinstance(board, ChipBoard)
    start = board.value()
    e = ctl._overlay("energie")
    # Ersten Baustein ans Ende schieben
    board.drop(start[0], True, None)
    assert board.value() == [*start[1:], start[0]]
    assert e.opt("bausteine") == board.value()
    # In die Ablage = ausblenden
    board.drop(start[1], False, None)
    assert start[1] not in e.opt("bausteine")
    assert start[1] in [c.key for c in board.pool.chips()]
    # Doppelklick holt ihn zurück (ans Ende)
    board.toggle(start[1])
    assert e.opt("bausteine")[-1] == start[1]
    # Echtes Ablegen mit der Maus: vor den ersten Baustein der Reihe
    got = []
    opt = next(o for o in e.OPTIONS if o.key == "bausteine")
    solo = ChipBoard(opt, list(opt.default), got.append)
    qtbot.addWidget(solo)
    solo.resize(500, 200)
    solo.show()
    qtbot.waitExposed(solo)
    first = solo.act.chips()[0]
    try:
        qtbot.waitUntil(lambda: first.geometry().width() > 10)
    except Exception as exc:  # Fehlersuche Windows-CI (wird wieder entfernt)
        raise AssertionError(
            f"act={solo.act.geometry()} pool={solo.pool.geometry()} solo={solo.geometry()} "
            f"vis={first.isVisible()} hint={first.sizeHint()} n={len(solo.act.chips())} "
            f"lay={solo.act.layout().geometry()} cnt={solo.act.layout().count()} "
            f"parent={first.parent() is solo.act} geo={[c.geometry() for c in solo.act.chips()][:3]}"
        ) from exc
    last_key = solo.value()[-1]
    mime = QMimeData()
    mime.setData(CHIP_MIME, last_key.encode())
    pos = first.geometry().topLeft() + QPoint(2, 3)
    ev = QDropEvent(
        QPointF(pos),
        Qt.DropAction.MoveAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    solo.act.dropEvent(ev)
    assert got[-1][0] == last_key
