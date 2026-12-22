"""Strategie (T6): Stint-Liste, Boxenfenster, Fahrerplan, Widget."""

from __future__ import annotations

import dataclasses
from pathlib import Path

from test_overlays import FakeSource

from boxenfunk.core.pitloss import PitLoss
from boxenfunk.core.tracker import LapUse, SessionTracker
from boxenfunk.model.race_state import CarState, Phase, PlayerState, RaceState, SessionKind
from boxenfunk.overlay.controller import Controller
from boxenfunk.overlay.demo import DemoRace
from boxenfunk.overlay.strategie import BLOCKS, StrategyOverlay
from boxenfunk.strategy.planer import PlanSettings, laps_and_stops, service_time, strategy_view
from boxenfunk.strategy.stints import Stint, StintLog

L = 5000.0


def _race(t: float, lap: int, dist=1000.0, ve=0.8, driver="Anna", **kw) -> RaceState:
    car = CarState("1", driver, "1", "T", "M", "m", "GT3", 1, class_position=1, laps=lap)
    car.lap_dist, car.speed, car.is_player, car.energy = dist, 50.0, True, ve
    car.last_lap = car.best_lap = car.est_lap_time = 100.0
    for k in ("in_pits", "speed"):
        if k in kw:
            setattr(car, k, kw.pop(k))
    base = {
        "session_kind": SessionKind.RENNEN,
        "session_end": 6 * 3600.0,
        "max_laps": None,
        "phase": Phase.GRUEN,
        "player": PlayerState(energy=ve, tyre_wear=[0.9] * 4),
        **kw,
    }
    return RaceState(
        "LMU", 1000.0 + t, session_no=1, session_time=t, track="X", track_length=L,
        cars=[car], player_id="1", **base,
    )  # fmt: skip


def _tracker(per_lap: float, st: RaceState) -> SessionTracker:
    tr = SessionTracker()
    tr.update(st)
    tr.player.laps = [LapUse(i, 100.0, per_lap, None, False) for i in range(1, 6)]
    return tr


# -- Stint-Liste --


def _stop(log: StintLog, t: float, lap: int, driver: str, stand=40.0, ve=1.0) -> float:
    log.update(_race(t, lap, 4900, 0.02, log.stints[-1].driver, in_pits=True, speed=15.0))
    for k in range(int(stand)):
        log.update(_race(t + 10 + k, lap, 4950, 0.02, driver, in_pits=True, speed=0.0))
    log.update(_race(t + stand + 20, lap + 1, 300, ve, driver))
    return t + stand + 20


def test_stints_follow_stops_and_driver_changes():
    log = StintLog()
    log.update(_race(0, 0, 100, 1.0))
    log.update(_race(2000, 20))
    _stop(log, 2400, 24, "Anna")
    _stop(log, 5000, 49, "Ben")
    assert [(s.driver, s.lap0, s.lap1) for s in log.stints] == [
        ("Anna", 0, 24),
        ("Anna", 25, 49),
        ("Ben", 50, None),
    ]
    assert log.drivers() == ["Anna", "Ben"] and log.in_a_row() == 1
    assert log.drive_time("Ben", log.stints[-1].t0 + 60) == 60


def test_drive_through_is_no_new_stint():
    log = StintLog()
    log.update(_race(0, 0, 100, 1.0))
    log.update(_race(1000, 10, 4900, 0.5, in_pits=True, speed=15.0))
    log.update(_race(1020, 11, 200, 0.5))
    assert len(log.stints) == 1


def test_joining_late_marks_the_unknown_part():
    log = StintLog()
    log.update(_race(3000, 30, in_pits=True, speed=0.0))
    assert not log.stints  # mitten im Stopp: warten bis zur Ausfahrt
    log.update(_race(3030, 31))
    assert [s.known for s in log.stints] == [False, True]
    assert log.drivers() == ["Anna"]


def test_stints_survive_a_restart_but_not_a_new_race():
    log = StintLog()
    log.update(_race(0, 0, 100, 1.0))
    _stop(log, 2400, 24, "Ben")
    again = StintLog.from_cfg(log.to_cfg())
    again.update(_race(2600, 26, driver="Ben"))
    assert len(again.stints) == 2
    other = StintLog.from_cfg(log.to_cfg())
    st = _race(2600, 26, driver="Ben")
    st.wall_time += 86400  # morgen, gleiche Strecke
    other.update(st)
    assert [s.known for s in other.stints] == [False, True]
    assert StintLog.from_cfg({"rennen": ["x"], "stints": [{"quatsch": 1}]}).stints == []


# -- Rechnung --


def _view(st, per_lap=0.04, log=None, **cfg):
    log = log or StintLog()
    log.update(st)
    return strategy_view(st, _tracker(per_lap, st), log, PitLoss(), PlanSettings(**cfg))


def test_window_ends_with_the_last_safe_lap():
    # 80 % bei 4 % pro Runde = 20 Runden, 0,2 der laufenden Runde sind schon gefahren
    v = _view(_race(1000, 10, 1000, 0.8))
    assert v.window[1] == 10 + 19  # 20 + 0,2 − 0,3 Sicherheit → 19 Zieldurchfahrten
    assert v.laps_to == 19 and v.window[0] <= v.window[1]
    assert v.stops == len([s for s in v.segments if s.kind == "plan"])


def test_no_stop_needed_and_almost_empty_tank():
    v = _view(_race(20000, 190, 1000, 0.8, session_end=21000.0))
    assert v.stops == 0 and v.window is None
    v = _view(_race(1000, 10, 1000, 0.03))
    assert v.window == (11, 11) and v.laps_to == 1  # diese Runde rein


def test_last_stop_only_fills_what_is_needed():
    v = _view(_race(1000, 10, 1000, 0.4, session_end=None, max_laps=30))
    assert v.stops == 1 and 0.4 < v.fill < 0.6
    lo, hi = v.window
    # Auch beim frühesten Stopp reicht eine volle Füllung bis ins Ziel
    assert (30 - lo) * 0.04 <= 1.0 and hi == 19


def test_time_lost_in_the_pits_costs_laps():
    st = _race(0, 0, 0, 1.0, session_end=10000.0)
    without = laps_and_stops(st, 100.0, 0.0, 24, 24, 0.0)
    with_loss = laps_and_stops(st, 100.0, 0.0, 24, 24, 60.0)
    assert without == (100, 4) and with_loss[0] == 98


def test_saving_tip_only_when_realistic():
    # 100 Runden, 25 je Füllung mit Sicherheit nur 24: ein bisschen Sparen spart einen Stopp
    v = _view(_race(0, 1, 0, 1.0, session_end=None, max_laps=101))
    assert v.stops == 4 and v.save_per_lap is not None and v.save_per_lap < 0.04 * 0.08
    v = _view(_race(0, 1, 0, 1.0, session_end=None, max_laps=92))
    assert v.stops == 3 and v.save_per_lap is None


def test_driver_plan_double_stints_and_fairness():
    def plan(double):
        log = StintLog()
        log.key, log.start = ("LMU", "X", 1, "1"), 1000.0
        log.stints = [
            Stint("Anna", 0, 0, 2500, 25),
            Stint("Anna", 2560, 25, 5000, 50),
            Stint("Ben", 5060, 50),
        ]
        st = _race(6000, 60, 1000, 0.6, driver="Ben", session_end=20000.0)
        v = _view(st, log=log, double=double)
        return v, [s.driver for s in v.segments if s.kind == "plan"]

    v, names = plan(True)
    assert names[:3] == ["Ben", "Anna", "Anna"] and not v.driver_change
    v, names = plan(False)
    assert names[0] == "Anna" and v.driver_change


def test_tyres_run_parallel_to_the_driver_change():
    assert service_time(40, 12, False, "lmu") == 52
    assert service_time(40, 12, True, "lmu") == 52  # 8h Bahrain: 51,8 s
    assert service_time(40, 0, True, "lmu") == 50


def test_yellow_makes_the_forecast_invalid():
    st = dataclasses.replace(_race(1000, 10), phase=Phase.GELB)
    v = _view(st)
    assert v.yellow and v.rejoin is None


# -- Widget --


def test_widget_draws_every_block_and_state(qtbot):
    d = DemoRace()
    o = StrategyOverlay(1.0)
    qtbot.addWidget(o)
    o.preview_setup(d.state)
    for ids in ([k for k, _, _ in BLOCKS], ["left"], []):
        for span in ("ganz", "2h"):
            o.set_opts({**o.opts, "bausteine": ids, "zeitleiste": span})
            o.set_data(d.state, d.tracker)
            assert not o.grab().isNull()
    assert o._view.drivers and o._view.window
    # Training: Hinweis statt Zahlen
    q = DemoRace(kind=SessionKind.QUALI)
    o._calc_at = None
    o.set_data(q.state, q.tracker)
    assert o._view is None and not o.grab().isNull()


def test_controller_keeps_the_stint_list_running(qtbot, tmp_path: Path):
    c = Controller(FakeSource(), tmp_path / "cfg.json", tmp_path / "logos")
    qtbot.addWidget(c.window)
    for _ in range(3):
        c.tick()
    assert c.stints.stints and (tmp_path / "stints.json").exists()
    assert c._overlay("strategie").log is c.stints and not c.enabled["strategie"]
    c.close()
