"""Stint-Liste des eigenen Autos: wer ist wann gefahren (W-01).

Läuft im Hintergrund das ganze Rennen mit, auch wenn ein Teamkollege fährt und du zuschaust. Ein
neuer Stint beginnt nach jedem Boxenstopp (Auto stand, wurde betankt oder der Fahrer hat
gewechselt). Eine Durchfahrtsstrafe zählt nicht. Fahrerwechsel erkennt Boxenfunk am Namen des
Fahrers im Auto.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from boxenfunk.model.race_state import Phase, RaceState, SessionKind

MIN_STAND = 3.0  # s Stillstand in der Boxengasse, ab dem es ein Stopp war
MIN_REFILL = 0.04  # so viel VE/Tank mehr = getankt
SAME_RACE = 600.0  # s: so weit darf der errechnete Rennstart nach einem Neustart abweichen
RUNNING = (Phase.GRUEN, Phase.GELB, Phase.ENDE)


@dataclass
class Stint:
    driver: str
    t0: float  # Sekunden seit Rennbeginn
    lap0: int
    t1: float | None = None  # None = läuft noch
    lap1: int | None = None
    wear0: float | None = None  # schlechtester Reifen zu Beginn (1 = neu)
    known: bool = True  # False = vor dem Start von Boxenfunk, Fahrer unbekannt


class StintLog:
    def __init__(self) -> None:
        self.key: tuple | None = None
        self.start: float | None = None  # Uhrzeit des Rennstarts (Unix-Sekunden)
        self.stints: list[Stint] = []
        self.changed = False  # Stint begonnen oder beendet (zum Speichern)
        self._in_t: float | None = None  # Zeitpunkt der Einfahrt in die Boxengasse
        self._in_lap = 0
        self._in_level: float | None = None
        self._stand = 0.0
        self._last_t: float | None = None

    @property
    def current(self) -> Stint | None:
        s = self.stints[-1] if self.stints else None
        return s if s is not None and s.t1 is None else None

    def reset(self, key: tuple | None) -> None:
        self.key = key
        self.stints = []
        self._in_t = self._last_t = None

    def update(self, st: RaceState | None) -> None:
        if (
            st is None
            or st.replay
            or st.session_kind != SessionKind.RENNEN
            or st.phase not in RUNNING
        ):
            return
        me = st.player_car()
        if me is None:
            return
        t = st.session_time
        key = (st.sim, st.track, st.session_no, me.car_id)
        if key != self.key or (self._last_t is not None and t + 5 < self._last_t):
            self.reset(key)
        elif self._last_t is None and abs(st.wall_time - t - (self.start or 0)) > SAME_RACE:
            self.reset(key)  # gespeicherte Liste stammt aus einem früheren Rennen
        self.start = st.wall_time - t
        dt = t - self._last_t if self._last_t is not None else 0.0
        self._last_t = t
        if not self.stints:
            # iRacing zählt schon beim Überfahren der Startlinie Runde 1, deshalb erst ab 2
            late = me.laps >= 2
            if me.in_pits and late:
                return  # mitten im Stopp dazugekommen: der Stint beginnt mit der Ausfahrt
            if late:  # Boxenfunk kam erst während des Rennens dazu
                self.stints.append(Stint("", 0.0, 0, t, me.laps, known=False))
            self.stints.append(Stint(me.driver, t if late else 0.0, me.laps))
            self.changed = True
        level = me.energy
        if st.player is not None and st.player.energy is None and st.player.fuel_capacity:
            level = (st.player.fuel or 0.0) / st.player.fuel_capacity
        if me.in_pits:
            if self._in_t is None:
                self._in_t, self._in_lap, self._in_level, self._stand = t, me.laps, level, 0.0
            if me.speed < 0.5 and 0 < dt < 5:
                self._stand += dt
            return
        self._note_wear(st)
        cur = self.current
        if cur is None:
            self.stints.append(Stint(me.driver, t, me.laps))
            self.changed = True
            return
        swapped = bool(me.driver) and me.driver != cur.driver
        if self._in_t is not None:
            refilled = (
                level is not None
                and self._in_level is not None
                and level > self._in_level + MIN_REFILL
            )
            # Vor der ersten Runde steht man noch in der Startaufstellung bzw. Box
            stopped = self._stand >= MIN_STAND and self._in_t - cur.t0 > 30
            t_in, lap_in = self._in_t, self._in_lap
            self._in_t = None
            if swapped or refilled or stopped:
                self._next(t_in, lap_in, me.driver, t, me.laps)
                self._note_wear(st)
        elif swapped:  # Wechsel nicht gesehen (z. B. kurze Unterbrechung)
            self._next(t, me.laps, me.driver, t, me.laps)

    def _note_wear(self, st: RaceState) -> None:
        w = st.player.tyre_wear if st.player is not None else []
        if self.current is not None and self.current.wear0 is None and len(w) == 4 and min(w) > 0:
            self.current.wear0 = min(w)

    def _next(self, t1: float, lap1: int, driver: str, t0: float, lap0: int) -> None:
        cur = self.stints[-1]
        cur.t1, cur.lap1 = t1, lap1
        self.stints.append(Stint(driver, t0, lap0))
        self.changed = True

    # -- Auswertung --

    def drivers(self) -> list[str]:
        """Fahrer in der Reihenfolge ihres ersten Einsatzes."""
        return list(dict.fromkeys(s.driver for s in self.stints if s.known and s.driver))

    def drive_time(self, driver: str, now: float) -> float:
        return sum(
            (s.t1 if s.t1 is not None else now) - s.t0
            for s in self.stints
            if s.known and s.driver == driver
        )

    def in_a_row(self) -> int:
        """So viele Stints fährt der jetzige Fahrer schon hintereinander (mit dem laufenden)."""
        n = 0
        for s in reversed(self.stints):
            if s.driver != self.stints[-1].driver:
                break
            n += 1
        return n

    # -- Speichern (ein Neustart mitten im Rennen verliert nichts) --

    def to_cfg(self) -> dict:
        return {
            "rennen": list(self.key or ()),
            "start": self.start,
            "stints": [asdict(s) for s in self.stints],
        }

    @staticmethod
    def from_cfg(d: dict) -> StintLog:
        log = StintLog()
        try:
            stints = [Stint(**s) for s in d.get("stints", [])]
            key = tuple(d.get("rennen", ()))
            start = float(d.get("start") or 0)
        except (TypeError, ValueError, AttributeError):
            return log
        if key and stints:
            log.key, log.stints, log.start = key, stints, start
        return log
