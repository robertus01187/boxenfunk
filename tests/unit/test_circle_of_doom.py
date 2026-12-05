"""Circle of Doom: Boxenverlust lernen, Platz nach dem Stopp, Widget und Einstellfenster."""

from __future__ import annotations

import json
from pathlib import Path

from fake_iracing import FakeIRacing
from test_iracing_overlay import _live, _run
from test_overlays import FakeSource

from boxenfunk.adapters.lmu.rest import parse_estimate
from boxenfunk.core.pitloss import FULL_TANK, DoomSettings, PitLoss, doom_view
from boxenfunk.model.race_state import CarState, Phase, PlayerState, RaceState, SessionKind
from boxenfunk.overlay import options
from boxenfunk.overlay.cod import DoomOverlay, fmt_gap
from boxenfunk.overlay.controller import Controller
from boxenfunk.overlay.demo import DemoRace

L = 5000.0
V = 50.0  # m/s → 100 s pro Runde


def _car(cid: str, cls: str, laps: int, dist: float, **kw) -> CarState:
    return CarState(
        car_id=cid,
        driver=kw.pop("driver", f"Fahrer {cid}"),
        number=cid,
        team="",
        model="",
        brand="",
        car_class=cls,
        position=1,
        laps=laps,
        lap_dist=dist,
        speed=kw.pop("speed", V),
        **kw,
    )


def _state(t: float, cars: list[CarState], energy: float = 0.5) -> RaceState:
    return RaceState(
        sim="LMU",
        wall_time=t,
        session_kind=SessionKind.RENNEN,
        session_no=1,
        session_time=t,
        session_end=None,
        max_laps=None,
        phase=Phase.GRUEN,
        track="Teststrecke",
        track_length=L,
        cars=cars,
        player=PlayerState(energy=energy, tyre_wear=[0.9] * 4),
        player_id="me",
    )


def _drive_and_stop(pl: PitLoss) -> None:
    """3 saubere Runden, dann Boxenstopp: Boxengasse von 4800 m bis 300 m mit 20 m/s,
    in der Mitte 30 s stehen, dabei 75 % VE nachfüllen."""
    t, total = 0.0, 0.0
    while total < 3.5 * L:  # gerade Runden fahren, Einfahrt in Runde 4
        total += V * 0.2
        t += 0.2
        laps, d = divmod(total, L)
        pl.update(_state(t, [_car("me", "GT3", int(laps), d, last_lap=100.0)], 0.1))
    while total % L < 4800:
        total += V * 0.2
        t += 0.2
        laps, d = divmod(total, L)
        pl.update(_state(t, [_car("me", "GT3", int(laps), d)], 0.1))
    # Boxengasse
    lane, stood = 0.0, 0.0
    energy = 0.1
    while lane < 500:
        if lane >= 250 and stood < 30:
            stood += 0.2
            t += 0.2
            energy = 0.1 + 0.75 * stood / 30
            speed = 0.0
        else:
            lane += 20 * 0.2
            total += 20 * 0.2
            t += 0.2
            speed = 20.0
        laps, d = divmod(total, L)
        pl.update(_state(t, [_car("me", "GT3", int(laps), d, in_pits=True, speed=speed)], energy))
    for _ in range(10):
        total += V * 0.2
        t += 0.2
        laps, d = divmod(total, L)
        pl.update(_state(t, [_car("me", "GT3", int(laps), d)], 0.85))


def test_learns_pit_lane_loss_and_refuel_time():
    pl = PitLoss()
    assert pl.pass_time("Teststrecke") == (25.0, False)  # Startwert
    _drive_and_stop(pl)
    assert pl.ref.ready() and abs(pl.ref.pace - 100.0) < 0.5
    rec = pl.last_stop
    assert rec is not None
    # Boxengasse 25 s fahren + 30 s stehen, dieselbe Strecke normal 10 s → 15 s Durchfahrt
    assert abs(rec["standzeit"] - 30.0) < 0.5
    assert abs(rec["durchfahrt"] - 15.0) < 1.0
    v, learned = pl.pass_time("Teststrecke")
    assert learned and abs(v - 15.0) < 1.0
    assert abs(pl.full_tank("Teststrecke") - 40.0) < 1.5  # 30 s für 75 %
    assert pl.changed
    # Gespeichert und wieder geladen
    again = PitLoss(json.loads(json.dumps(pl.to_cfg())))
    assert again.pass_time("Teststrecke") == pl.pass_time("Teststrecke")
    assert pl.full_tank("andere Strecke") == FULL_TANK


def test_position_after_stop_and_neighbours():
    pl = PitLoss()
    # Ich bei 2500 m, Runde 10. Mit 30 s Verlust (= 1500 m) lande ich bei 1000 m.
    me = _car("me", "GT3", 10, 2500.0, class_position=1, est_lap_time=100.0)
    cars = [
        me,
        _car("a", "GT3", 10, 2000.0),  # jetzt hinter mir, nach dem Stopp vor mir
        _car("b", "GT3", 10, 1200.0),  # knapp vor dem Geist
        _car("c", "GT3", 10, 800.0),  # knapp hinter dem Geist
        _car("d", "GT3", 9, 4000.0),  # eine Runde zurück
        _car("h", "Hyper", 10, 1100.0, best_lap=80.0),  # andere (schnellere) Klasse
    ]
    me.best_lap = 100.0
    st = _state(0.0, cars)
    v = doom_view(st, pl, DoomSettings(custom=30.0, neighbours=2, uncertainty=True))
    assert v is not None
    assert v.pos_class == 3 and v.pos_overall == 4 and v.now_class == 1
    assert abs(v.ghost_frac - 0.2) < 1e-6 and abs(v.me_frac - 0.5) < 1e-6
    # ± 3 s = ± 150 m: zwischen 850 und 1150 m → P3, „c“ bei 800 m bleibt dahinter
    assert v.rng == (3, 3)
    names = [r.number for r in v.rows]
    assert names == ["b", "h", "me", "c", "d"]
    gaps = {r.number: r.gap for r in v.rows}
    assert abs(gaps["b"] - 4.0) < 0.01 and abs(gaps["c"] + 4.0) < 0.01
    assert next(r for r in v.rows if r.number == "h").faster
    # Andere Klassen ausblenden: nur GT3 in Liste und Kreis
    v2 = doom_view(st, pl, DoomSettings(custom=30.0, neighbours=1, other_classes="aus"))
    assert [r.number for r in v2.rows] == ["b", "me", "c"]
    assert all(d.same_class for d in v2.dots)
    # Größerer Verlust (60 s = 3000 m): Geist bei −500 m → Runde 9 bei 4500 m, hinter „d“
    v3 = doom_view(st, pl, DoomSettings(custom=60.0))
    assert v3.pos_class == 4 and abs(v3.ghost_frac - 0.9) < 1e-6
    assert fmt_gap(-13.06, 0) == "−13,1 s" and fmt_gap(8.8, 0) == "+8,8 s"
    assert fmt_gap(130.0, 1) == "+1 R"


def test_stop_time_from_pit_menu_and_settings():
    pl = PitLoss()
    me = _car("me", "GT3", 10, 2500.0, est_lap_time=100.0)
    st = _state(0.0, [me], energy=0.25)
    # Ohne Boxenmenü: 75 % nachfüllen (voll) = 30 s, Reifen 12 s, Durchfahrt 25 s
    s = DoomSettings(fill="voll", menu=False, tyres=True, driver=False)
    assert abs(doom_view(st, pl, s).loss - (25 + 30 + 12)) < 0.01
    s.driver = True
    assert abs(doom_view(st, pl, s).loss - (25 + 30 + 12 + 10)) < 0.01
    # LMU: Standzeit, die das Spiel fürs eingestellte Boxenmenü schätzt
    st.player.pit_menu_time = 44.0
    s = DoomSettings(menu=True)
    v = doom_view(st, pl, s)
    assert v.menu and abs(v.loss - (25 + 44)) < 0.01
    # iRacing: Tankmenge und Reifen aus dem Boxenmenü
    st.player.pit_menu_time = None
    st.player.fuel_capacity = 100.0
    st.player.pit_menu_fuel = 50.0
    st.player.pit_menu_tyres = False
    v = doom_view(st, pl, s, game="iracing")
    assert abs(v.loss - (25 + 20)) < 0.01


def test_lmu_rest_answer_is_read():
    assert parse_estimate(b'{"total": 41.5, "damage": 0}') == 41.5
    assert parse_estimate(b'{"total": 0}') is None
    assert parse_estimate(b"kaputt") is None


def test_iracing_pit_menu_is_translated():
    sim = FakeIRacing()
    src = _live(sim)
    st = _run(src, sim, 5)
    assert st.player.pit_menu_fuel == 25.0 and st.player.pit_menu_tyres is False
    sim.pit_flags = 0x0F  # nur Reifen
    st = _run(src, sim, 1)
    assert st.player.pit_menu_fuel == 0.0 and st.player.pit_menu_tyres is True


def test_widget_paints_all_three_views(qtbot):
    demo = DemoRace()
    heights = {}
    for mode in ("beides", "kreis", "liste"):
        o = DoomOverlay(1.0)
        qtbot.addWidget(o)
        o.set_opts({**options.defaults(o.OPTIONS), "anzeige": mode})
        o.set_data(demo.state, demo.tracker)
        assert o._view is not None and o._view.pos_class >= 1
        assert not o.grab().isNull()
        heights[mode] = o.height()
    assert heights["liste"] < heights["kreis"] < heights["beides"]
    # Breiter ziehen: der Kreis wächst mit, die Höhe auch
    o.set_opts({**options.defaults(o.OPTIONS), "anzeige": "kreis"})
    h0 = o.height()
    o.set_stretch(1.5, 1.0)
    assert o.height() > h0


def test_widget_registered_and_dialog_like_design(qtbot, tmp_path: Path):
    ctl = Controller(FakeSource(), tmp_path / "cfg.json", tmp_path / "logos")
    qtbot.addWidget(ctl.window)
    o = ctl._overlay("cod")
    assert o.pitloss is ctl.pitloss and not o.own_learner
    assert not ctl.enabled["cod"]  # neues Widget: erst an, wenn du es einschaltest
    d, _tabs = ctl.widget_dialogs["cod"]
    assert list(d.page_of) == ["Allgemein", "Rechnung"]
    # „auto“ hinter Reifen- und Fahrerwechsel, solange „Aus Boxenmenü übernehmen“ an ist
    d._set_game("lmu")
    assert not d.auto_badges["reifen"].isHidden() and not d.auto_badges["fahrer"].isHidden()
    assert not d.controls["reifen"].isEnabled()
    d._set_game("iracing")  # iRacing verrät den Fahrerwechsel nicht
    assert not d.auto_badges["reifen"].isHidden() and d.auto_badges["fahrer"].isHidden()
    assert d.controls["fahrer"].isEnabled()
    d._setv("boxenmenue", False)
    assert d.auto_badges["reifen"].isHidden() and d.controls["reifen"].isEnabled()
    assert ctl.widget_opts("cod", "iracing", d.sit)["boxenmenue"] is False
    # Vorschau läuft mit dem Beispielrennen
    ctl.set_shown("cod", True, "iracing", d.sit)
    d.step()
    assert d.preview._view is not None
