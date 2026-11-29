"""Stream-Look (Roberts Bild vom 29.11.2026): Schaltblitze, Sektoren, Wetter, SoF, Lizenz."""

from __future__ import annotations

from boxenfunk.adapters.iracing.translate import _grip, _lic_color, _sector_starts, _sky
from boxenfunk.core.revlights import COLORS, led_color, lit_count, rev_state
from boxenfunk.core.sectors import SectorLog, sector_edges, split
from boxenfunk.model.race_state import CarState, PlayerState
from boxenfunk.overlay import style
from boxenfunk.overlay.demo import DemoRace
from boxenfunk.overlay.widgets import (
    ALL_OVERLAYS,
    InputsOverlay,
    compass,
    header_item,
    sof,
)


def test_rev_lights_like_tinypedal_for_lmu():
    pl = PlayerState(rpm=0.0, rpm_max=9000.0, gear=3, gear_max=6)
    assert lit_count(rev_state(pl), 8) == 0
    pl.rpm = 9000 * 0.84 + 1  # knapp über dem Start: erste LED an (wie TinyPedal)
    assert lit_count(rev_state(pl), 8) == 1
    pl.rpm = 9000 * 0.90
    assert 3 <= lit_count(rev_state(pl), 8) <= 5
    pl.rpm = 9000 * 0.97  # Schaltpunkt: alles an und blinken
    st = rev_state(pl)
    assert st.shift and lit_count(st, 8) == 8
    pl.gear = 6  # im höchsten Gang wird nicht geblinkt
    assert not rev_state(pl).shift
    pl.limiter = True
    assert rev_state(pl).limiter
    # Eigener Startwert
    pl.limiter, pl.gear, pl.rpm = False, 3, 9000 * 0.7
    assert lit_count(rev_state(pl, 60), 8) >= 1
    assert lit_count(rev_state(pl), 8) == 0


def test_rev_lights_use_iracing_shift_lights():
    pl = PlayerState(rpm=7000.0, rpm_max=8500.0, gear=2, gear_max=6)
    pl.shift_first, pl.shift_rpm, pl.shift_blink = 6700.0, 8500.0, 8500.0
    st = rev_state(pl)
    assert 0 < st.lit < 0.3 and not st.shift
    pl.rpm = 8500.0
    assert rev_state(pl).shift
    # Eigener Startwert schaltet die Werte des Autos ab
    pl.rpm = 7000.0
    assert rev_state(pl, 84).lit == 0.0


def test_rev_colors_green_to_red():
    assert led_color(0, 8) == COLORS[0]  # außen grün
    assert led_color(7, 8) == COLORS[-1]  # innen rot
    assert led_color(0, 6) == COLORS[0] and led_color(5, 6) == COLORS[-1]


def test_inputs_rev_row_on_off(qtbot):
    o = InputsOverlay()
    qtbot.addWidget(o)
    h_off = o.preferred_size()[1]
    o.set_opts({**o.opts, "schaltblitze": True})
    assert o.preferred_size()[1] > h_off
    d = DemoRace(game="iracing")
    for _ in range(890):
        st = d.tick(0.2)
    o.set_data(st, d.tracker)
    cols = o.rev_colors(0.0)
    assert len(cols) == 16  # 8 je Seite
    assert cols[:8] == cols[8:][::-1]  # von außen zur Mitte, beide Seiten gleich
    assert any(c is not None for c in cols)
    o.set_opts({**o.opts, "sb_seiten": "eine", "sb_anzahl": "10"})
    assert len(o.rev_colors(0.0)) == 10
    assert not o.grab().isNull()


def test_sector_times_many_sectors():
    edges = sector_edges([0.0, 0.25, 0.5, 0.75], 4000.0, [1, 2])
    assert edges == [1000.0, 2000.0, 3000.0]
    assert sector_edges([], 4000.0, [1300.0, 2600.0]) == [1300.0, 2600.0]
    lap = [(d, d / 40.0) for d in range(0, 4000, 10)]  # 40 m/s
    secs = split(lap, edges, 100.0)
    assert [round(x, 3) for x in secs] == [25.0, 25.0, 25.0, 25.0]
    log = SectorLog()
    log.running(3, lap[:150], edges)  # bis 1490 m: Sektor 1 fertig
    assert [(e.lap, e.sector) for e in log.history] == [(3, 1)]
    log.finished(3, lap, edges, 100.0)
    assert [(e.lap, e.sector) for e in log.history][:2] == [(3, 4), (3, 3)]
    assert len(log.history) == 4  # nichts doppelt


def test_sof_compass_and_header_items():
    cars = [
        CarState(str(i), f"F{i}", str(i), "", "", "", "GT3", i + 1, irating=ir)
        for i, ir in enumerate((2000, 2000, 2000))
    ]

    class St:
        pass

    st = St()
    st.cars = cars
    assert sof(st, "GT3") == 2000
    assert sof(st, "LMP2") is None
    assert compass(0.0) == "N" and compass(3.1416) == "S" and compass(1.5708) == "O"
    d = DemoRace(game="iracing")
    for _ in range(50):
        rs = d.tick(0.5)
    me = rs.player_car()
    assert header_item("sof", rs, d.tracker, me).startswith("SoF ")
    assert header_item("hum", rs, d.tracker, me) == "Feuchte 56%"
    assert header_item("grip", rs, d.tracker, me) == "Grip niedrig"
    assert header_item("inc", rs, d.tracker, me) == "2x/17"
    assert header_item("klasse", rs, d.tracker, me) == "GT3"


def test_iracing_helpers():
    assert _sky(2, 0.0) == 3 and _sky(0, None) == 0 and _sky(3, 0.5) == 9 and _sky(None, 0) is None
    assert _grip("low usage") == "niedrig" and _grip("carry over") == "alt" and _grip("") == ""
    assert _lic_color(16706564) == "#feec04"
    si = {"SplitTimeInfo": {"Sectors": [{"SectorStartPct": 0.0}, {"SectorStartPct": 0.31}]}}
    assert _sector_starts(si) == [0.0, 0.31]
    assert _sector_starts({}) == []


def test_stream_style_and_new_widgets_paint(qtbot):
    style.apply_style("design_4")
    try:
        for game in ("lmu", "iracing"):
            d = DemoRace(game=game)
            for _ in range(400):
                st = d.tick(0.5)
            for cls in ALL_OVERLAYS:
                o = cls()
                qtbot.addWidget(o)
                if cls.key == "standings":
                    o.set_opts(
                        {
                            **o.opts,
                            "kopf2_bausteine": ["air", "track", "hum", "grip"],
                            "kopf_ausrichtung": "verteilt",
                            "spalten": [*o.opts["spalten"], "lic"],
                        }
                    )
                if cls.key == "relative":
                    o.set_opts({**o.opts, "lizenz": True, "kopf_verteilt": True})
                o.set_data(st, d.tracker)
                assert not o.grab().isNull()
    finally:
        style.apply_style(style.DEFAULT)
    keys = [c.key for c in ALL_OVERLAYS]
    assert "wetter" in keys and "sektoren" in keys


def test_stream_look_button_sets_everything(qtbot, tmp_path):
    import json

    from test_overlays import FakeSource

    from boxenfunk.overlay.controller import Controller

    ctl = Controller(FakeSource(), tmp_path / "cfg.json", tmp_path / "logos")
    qtbot.addWidget(ctl.window)
    # Eigene Einstellung, die bleiben muss
    ctl.set_widget_opt("standings", "top", 5, "iracing", "rennen")
    ctl.apply_stream_look()
    try:
        assert style.current.key == "design_4"
        cfg = json.loads((tmp_path / "cfg.json").read_text(encoding="utf-8"))
        assert cfg["style"] == "design_4"
        for game in ("lmu", "iracing"):
            for sit in ("training", "rennen", "zuschauen"):
                assert ctl.widget_opts("inputs", game, sit)["schaltblitze"] is True
                st = ctl.widget_opts("standings", game, sit)
                assert st["kopf2_bausteine"] == ["air", "track", "hum", "grip"]
                assert ctl.is_shown("wetter", game, sit) and ctl.is_shown("sektoren", game, sit)
            # Garage bleibt, wie sie war
            assert not ctl.widget_opts("inputs", game, "garage")["schaltblitze"]
        assert ctl.widget_opts("standings", "iracing", "rennen")["top"] == 5
        live = {o.key: o for o in ctl.overlays}
        assert live["inputs"].opt("schaltblitze")
        assert live["standings"].x() < live["relative"].x()
        assert live["wetter"].y() < live["relative"].y()
    finally:
        style.apply_style(style.DEFAULT)
