"""Sammelt während eines Rennens alles, was die Renningenieur-Seite braucht.

Bekommt laufend ``RaceState`` (live oder aus einer Aufnahme) und merkt sich für das eigene Auto
Runden, Stints, Boxenstopps, VE/Sprit, Klassenplatz und Wetter. Aus einer Aufnahme mit mehreren
Rennen zählt am Ende das längste.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from boxenfunk.model.race_state import CarState, Phase, RaceState, SessionKind
from boxenfunk.strategy.stints import RUNNING, StintLog

MIN_REFILL = 0.04


@dataclass
class Lap:
    no: int
    time: float | None
    driver: str
    stint: int
    t: float  # Rennzeit am Rundenende
    kind: str = ""  # "in" | "out" | "start" | ""
    level: float | None = None  # VE bzw. Tank am Rundenende (Anteil)
    pos: int = 0
    track_temp: float | None = None
    air_temp: float | None = None
    rain: float = 0.0
    points: float | None = None  # Fehlerpunkte, die in dieser Runde dazukamen


@dataclass
class Stop:
    stint: int  # Stint, der mit diesem Stopp endet
    lap: int
    t_in: float
    t_out: float = 0.0
    stand: float = 0.0
    level_in: float | None = None
    level_out: float | None = None
    wear_in: float | None = None
    tyres: bool | None = None
    driver_change: bool = False


@dataclass
class OtherStop:
    lap: int  # meine Runde
    number: str
    driver: str
    ahead: bool


@dataclass
class Race:
    key: tuple
    sim: str
    track: str
    car: str = ""
    number: str = ""
    car_class: str = ""
    start_wall: float = 0.0
    now: float = 0.0
    end: float | None = None
    max_laps: int | None = None
    finished: bool = False
    frac: float = 0.0  # Anteil der laufenden Runde
    level: float | None = None
    level_kind: str = ""  # "energy" | "fuel"
    laps: list[Lap] = field(default_factory=list)
    stops: list[Stop] = field(default_factory=list)
    others: list[OtherStop] = field(default_factory=list)
    start_level: dict[int, float] = field(default_factory=dict)  # Stint → VE/Tank zu Beginn
    log: StintLog = field(default_factory=StintLog)


def _level(st: RaceState, me: CarState) -> tuple[float | None, str]:
    if me.energy is not None:
        return me.energy, "energy"
    p = st.player
    if p is not None and p.fuel is not None and p.fuel_capacity:
        return p.fuel / p.fuel_capacity, "fuel"
    return None, ""


class Collector:
    def __init__(self) -> None:
        self.races: list[Race] = []
        self._lap: int | None = None
        self._stop: Stop | None = None
        self._entered = False  # in der laufenden Runde an die Box gefahren
        self._left = False  # in der laufenden Runde aus der Box gekommen
        self._last_t: float | None = None
        self._points: float | None = None
        self._lap_points: float | None = None
        self._rain = 0.0
        self._others: dict[str, tuple[bool, float, bool]] = {}  # Auto → (nah, Stillstand, vor mir)

    @property
    def race(self) -> Race | None:
        return self.races[-1] if self.races else None

    def best_race(self) -> Race | None:
        """Das längste Rennen mit mindestens zwei Runden."""
        good = [r for r in self.races if len(r.laps) >= 2]
        return max(good, key=lambda r: len(r.laps)) if good else None

    def update(self, st: RaceState | None) -> None:
        if st is None or st.replay or st.session_kind != SessionKind.RENNEN:
            return
        me = st.player_car()
        if me is None or st.phase not in RUNNING:
            return
        t = st.session_time
        key = (st.sim, st.track, st.session_no, me.car_id)
        if self.race is None or self.race.key != key or t + 5 < self.race.now:
            self.races.append(Race(key, st.sim, st.track, start_wall=st.wall_time - t))
            self._lap = self._stop = self._last_t = self._points = self._lap_points = None
            self._entered = self._left = False
            self._rain = 0.0
            self._others = {}
        r = self.race
        dt = t - self._last_t if self._last_t is not None else 0.0
        self._last_t = t
        r.car, r.number, r.car_class = me.model, me.number, me.car_class
        r.now, r.end, r.max_laps = t, st.session_end, st.max_laps
        r.finished = r.finished or me.finished or st.phase == Phase.ENDE
        r.frac = min(max(me.lap_dist / st.track_length, 0.0), 1.0) if st.track_length else 0.0
        level, kind = _level(st, me)
        if level is not None:
            r.level, r.level_kind = level, kind
        self._track_points(st)
        self._rain = max(self._rain, st.rain or 0.0, st.wetness or 0.0)
        r.log.update(st)
        if level is not None and r.log.current is not None and not me.in_pits:
            r.start_level.setdefault(len(r.log.stints) - 1, level)
        self._own_pit(st, me, t, dt, level)
        self._own_lap(st, me, t, level)
        self._other_stops(st, me, dt)

    def _track_points(self, st: RaceState) -> None:
        """Fehlerpunkte (LMU Streckenlimits, iRacing Incidents): nur solange du selbst fährst."""
        p = st.player
        if p is None or st.spectating:
            self._points = None
            return
        v = p.incidents if p.incidents is not None else p.track_limits_points
        if v is None:
            return
        if self._points is not None:
            self._lap_points = (self._lap_points or 0.0) + max(0.0, float(v) - self._points)
        elif self._lap_points is None:
            self._lap_points = 0.0
        self._points = float(v)

    def _own_pit(self, st: RaceState, me: CarState, t: float, dt: float, level) -> None:
        r = self.race
        wear = st.player.tyre_wear if st.player is not None else []
        worst = min(wear) if len(wear) == 4 else None
        s = self._stop
        if me.in_pits:
            if s is None:
                if not r.laps and me.laps == 0 and t < 60:
                    return  # Startaufstellung/Boxengasse vor dem Start
                n = max(0, len(r.log.stints) - 1)
                s = self._stop = Stop(n, me.laps, t, level_in=level, wear_in=worst)
                s.driver_change = False
                self._entered = True
                self._driver_in = me.driver
            if me.speed < 0.5 and 0 < dt < 5:
                s.stand += dt
            if level is not None:  # bis zum Auffüllen sinkt der Stand noch etwas
                s.level_in = level if s.level_in is None else min(s.level_in, level)
            return
        if s is None:
            return
        self._stop = None
        self._left = True
        s.t_out, s.level_out = t, level
        s.driver_change = me.driver != self._driver_in
        if worst is not None and s.wear_in is not None:
            s.tyres = worst > s.wear_in + 0.02
        refilled = s.level_in is not None and level is not None and level > s.level_in + MIN_REFILL
        if s.stand >= 3 or refilled or s.driver_change:
            r.stops.append(s)

    def _own_lap(self, st: RaceState, me: CarState, t: float, level) -> None:
        r = self.race
        if self._lap is None:
            self._lap = me.laps
            return
        if me.laps <= self._lap:
            self._lap = me.laps
            return
        kind = "in" if self._entered else "out" if self._left else "start" if me.laps == 1 else ""
        # Führt Start/Ziel durch die Boxengasse, gehört die Einfahrt zur einen und die Ausfahrt
        # zur nächsten Runde
        r.laps.append(
            Lap(
                me.laps,
                me.last_lap,
                r.log.stints[-1].driver if r.log.stints else me.driver,
                max(0, len(r.log.stints) - 1),
                t,
                kind,
                level,
                me.class_position,
                st.track_temp,
                st.air_temp,
                self._rain,
                self._lap_points,
            )
        )
        self._lap = me.laps
        self._entered = self._left = False
        self._lap_points = 0.0 if self._points is not None else None
        self._rain = 0.0

    def _other_stops(self, st: RaceState, me: CarState, dt: float) -> None:
        """Stopps der Autos direkt vor und hinter mir in der Klasse (Platz bei der Einfahrt)."""
        for c in st.cars:
            if c.car_id == me.car_id or c.car_class != me.car_class or c.in_garage:
                continue
            was = self._others.get(c.car_id)
            if c.in_pits:
                diff = c.class_position - me.class_position
                if was is None:
                    self._others[c.car_id] = (abs(diff) == 1 and not me.in_pits, 0.0, diff < 0)
                    continue
                near, stand, ahead = was
                if c.speed < 0.5 and 0 < dt < 5:
                    stand += dt
                    if near and stand >= 3:
                        self.race.others.append(OtherStop(me.laps, c.number, c.driver, ahead))
                        near = False
                self._others[c.car_id] = (near, stand, ahead)
            elif was is not None:
                del self._others[c.car_id]
