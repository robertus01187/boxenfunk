"""0.8.5: Schriften, Flaggen-Simulation, Live-Positionen, Delta Feld/Optimal/Sektoren, Rad-LEDs."""

from __future__ import annotations

from pathlib import Path

from test_overlays import FakeSource

from boxenfunk.core.delta import DeltaTrace, FieldBest
from boxenfunk.core.views import live_order
from boxenfunk.core.wheels import WheelSlip
from boxenfunk.model.race_state import CarState, Phase, RaceState, SessionKind
from boxenfunk.overlay.controller import Controller


def _car(i: str, pos: int, laps: int, dist: float, **kw) -> CarState:
    return CarState(
        car_id=i,
        driver=i,
        number=i,
        team="",
        model="",
        brand="",
        car_class="GT3",
        position=pos,
        class_position=pos,
        laps=laps,
        lap_dist=dist,
        **kw,
    )


def test_fonts_load_and_narrow(qapp):
    from boxenfunk.overlay.base import FONT_FILES, _load_family, ov_font, set_font_override

    for stem in ("Rajdhani", "Titillium", "Barlow"):
        assert _load_family(stem) != "Segoe UI", stem
        assert stem in FONT_FILES
    prev = set_font_override("Barlow", True)
    f = ov_font(20)
    assert f.family() == "Barlow Condensed"
    assert f.letterSpacing() < 0
    set_font_override(*prev)
    assert ov_font(20).letterSpacing() == 0


def test_live_order_swaps_without_waiting_for_the_line():
    # Auto 2 ist auf der Strecke schon vorbei, das Spiel meldet noch Platz 2
    cars = [
        _car("a", 1, 10, 1000.0),
        _car("b", 2, 10, 1050.0),
        _car("c", 3, 9, 4000.0),
        _car("p", 4, 9, 100.0, in_pits=True),  # steht in der Box
        _car("d", 5, 9, 900.0),
        _car("x", 6, 3, 0.0, dnf=True),
    ]
    out = live_order(cars, 5000.0)
    assert [c.car_id for c in out] == ["b", "a", "c", "p", "d", "x"]
    assert [c.class_position for c in out] == [1, 2, 3, 4, 5, 6]
    assert cars[1].class_position == 2  # Original unverändert
    # Mehr als eine halbe Runde Unterschied (Startaufstellung, Zählerfehler): nicht tauschen
    grid = [_car("a", 1, 1, 10.0), _car("b", 2, 2, 4990.0)]
    assert [c.car_id for c in live_order(grid, 5000.0)] == ["a", "b"]


def _drive(tr: DeltaTrace, lap: int, laptime: float, last, L=3000.0, slow_sector=None):
    """Eine Runde fahren; ``slow_sector`` (0–2) kostet dort 1 s."""
    t = 0.0
    dist = 0.0
    while dist < L - 15:
        speed = L / laptime
        sec = min(2, int(dist / (L / 3)))
        if slow_sector == sec:
            speed = (L / 3) / (laptime / 3 + 1.0)
        tr.update(lap, dist, t, speed, lap * 1000 + t, False, last)
        t += 0.1
        dist += speed * 0.1
    return t


def test_optimal_lap_from_best_sectors_and_sector_bars():
    tr = DeltaTrace()
    tr.track_length = 3000.0
    _drive(tr, 1, 90.0, None)  # Einführungsrunde, zählt nicht
    t1 = _drive(tr, 2, 90.0, None, slow_sector=0)  # S1 langsam
    t2 = _drive(tr, 3, 90.0, t1, slow_sector=2)  # S3 langsam
    _drive(tr, 4, 90.0, t2)
    # Optimal = beide schnellen Teile: etwa 90 s, schneller als jede gefahrene Runde
    assert tr.optimal_time is not None
    assert tr.optimal_time < min(t1, t2) - 0.5
    assert abs(tr.optimal_time - 90.0) < 0.6
    # In Runde 4 fahre ich S1 schnell: gegen die letzte Runde (Runde 3, S3 langsam) gleich,
    # gegen Runde 2 als Bestzeit (S1 langsam) schneller
    secs = tr.sectors("last")
    assert secs[0] is not None and abs(secs[0]) < 0.3
    assert secs[2] is not None  # schon im dritten Sektor


def test_sector_bounds_from_game():
    tr = DeltaTrace()
    tr.track_length = 3000.0
    assert tr.sector_bounds() == [1000.0, 2000.0]
    tr.note_sector(1, 0.0)
    tr.note_sector(2, 1234.0)
    tr.note_sector(3, 2345.0)
    assert tr.sector_bounds() == [1234.0, 2345.0]


def test_field_best_records_fastest_lap_of_my_class():
    fb = FieldBest()
    L = 3000.0
    me = _car("me", 2, 0, 0.0, is_player=True)
    rival = _car("r", 1, 0, 0.0)
    other = _car("o", 3, 0, 0.0)
    other.car_class = "Hyper"
    t = 0.0
    for step in range(0, 2700):  # 270 s
        t = step * 0.1
        for c, lt in ((me, 92.0), (rival, 88.0), (other, 80.0)):
            done = t / lt
            new_laps = int(done)
            if new_laps != c.laps and new_laps >= 1:
                c.last_lap = lt
            c.laps = new_laps
            c.lap_dist = (done - new_laps) * L
        st = RaceState(
            sim="LMU",
            wall_time=t,
            session_kind=SessionKind.RENNEN,
            session_no=1,
            session_time=t,
            session_end=None,
            max_laps=None,
            phase=Phase.GRUEN,
            track="x",
            track_length=L,
            cars=[rival, me, other],
            player_id="me",
        )
        fb.update(st)
    assert fb.car_id == "r"  # Hypercar zählt nicht (andere Klasse)
    assert fb.time == 88.0
    # Verlauf passt zur Rundenzeit: halbe Strecke nach etwa 44 s
    from boxenfunk.core.delta import interp

    assert abs(interp(fb.trace, L / 2) - 44.0) < 0.3


def test_wheel_slip_lock_and_spin():
    ws = WheelSlip()
    v = 40.0
    rot = -v / 0.33
    for i in range(50):  # geradeaus: Halbmesser lernen
        ws.update([rot] * 4, v, i * 0.02)
    assert abs(ws.radius[0] - 0.33) < 0.01 and abs(ws.radius[1] - 0.33) < 0.01
    ws.update([rot * 0.1, rot, rot, rot * 1.3], v, 1.02)
    assert ws.locked(0.15) == [True, False, False, False]
    assert ws.spinning(0.15) == [False, False, False, True]
    # iRacing liefert keine Raddrehzahl: nichts leuchtet
    ws.update(None, v, 1.04)
    assert ws.locked(0.15) == [False] * 4


def test_inputs_leds_left_right_front_rear(qtbot):
    from boxenfunk.overlay.demo import DemoRace
    from boxenfunk.overlay.widgets import InputsOverlay

    o = InputsOverlay()
    qtbot.addWidget(o)
    demo = DemoRace()
    lit = set()
    for _ in range(400):
        demo.tick(0.05)
        o.set_data(demo.state, demo.tracker)
        for side in (0, 1):
            cols = o.led_colors(side, 6, 0.0, flicker=False)
            for i, c in enumerate(cols):
                if c is not None:
                    lit.add((side, "vorne" if i < 3 else "hinten", c.name()))
    # Demo: links vorne blockiert (rot), rechts hinten dreht durch (lila)
    assert (0, "vorne", "#ff3b30") in lit
    assert (1, "hinten", "#c86bff") in lit
    assert not any(s == 1 and pos == "vorne" for s, pos, _ in lit)


def test_flag_simulation_buttons(qtbot, tmp_path: Path):
    ctl = Controller(FakeSource(), tmp_path / "cfg.json", tmp_path / "logos")
    qtbot.addWidget(ctl.window)
    d, _ = ctl.widget_dialogs["flaggen"]
    d.show()
    d.game_seg._click("lmu")
    d.sim_buttons["ziel"].click()
    assert "ziel" in d.preview.sim
    assert "ziel" in [f.kind for f in d.preview._shown()]
    d.sim_buttons["gelb"].click()
    assert "gelb" not in [f.kind for f in d.preview._shown()]
    d._seq_start()
    assert d.preview.sim == {"gruen"}
    for _ in range(20):
        d._seq_next()
    assert d.preview.sim == {"gelb", "blau", "pit"}
    # Box angefordert gibt es in iRacing nicht
    d.game_seg._click("iracing")
    assert not d.sim_buttons["pit"].isEnabled()
    assert "pit" not in d.preview.sim
    d.hide()
