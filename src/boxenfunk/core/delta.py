"""Eigenes Delta zu einer gespeicherten Runde (letzte Runde, Bestzeit im Stint).

LMU liefert nur das Delta zur eigenen Bestzeit (``mDeltaBest``). Für andere Vergleiche zeichnet
Boxenfunk wie TinyPedal (GPLv3, ``module/module_delta.py``) jede Runde als Liste
(Meter seit Start/Ziel, Rundenzeit) auf. Delta = jetzige Rundenzeit − Zeit der Vergleichsrunde
an derselben Stelle (dazwischen geradlinig gerechnet). Zwischen zwei Positionsmeldungen
(LMU: 5-mal pro Sekunde) wird die Position wie bei TinyPedal mit dem Tempo weitergeschätzt.
Runden mit Boxenbesuch werden nicht gespeichert.
"""

from __future__ import annotations

from bisect import bisect_left

MIN_STEP = 10.0  # m zwischen zwei Messpunkten (TinyPedal minimum_delta_distance)
TELEPORT = 100.0  # m Sprung = zurückgesetzt, Runde verwerfen
SMOOTH = 0.35  # Glättung (Anteil des neuen Werts)


def interp(trace: list[tuple[float, float]], dist: float) -> float | None:
    """Zeit der gespeicherten Runde an der Stelle ``dist``."""
    if len(trace) < 2:
        return None
    dists = [d for d, _ in trace]
    i = bisect_left(dists, dist)
    if i <= 0:
        return trace[0][1]
    if i >= len(trace):
        return trace[-1][1]
    (d0, t0), (d1, t1) = trace[i - 1], trace[i]
    if d1 <= d0:
        return t0
    return t0 + (t1 - t0) * (dist - d0) / (d1 - d0)


class DeltaTrace:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.raw: list[tuple[float, float]] = []
        self.last: list[tuple[float, float]] = []
        self.stint_best: list[tuple[float, float]] = []
        self.stint_best_time: float | None = None
        self.lap_no: int | None = None
        self.pit_lap = True
        self.recording = False
        self._pos_seen: float | None = None
        self._pos_est = 0.0
        self._t_seen: float | None = None
        self.delta: dict[str, float | None] = {"last": None, "stint": None}

    def update(
        self,
        laps: int,
        lap_dist: float,
        lap_time: float | None,
        speed: float,
        now: float | None,
        in_pits: bool,
        last_lap: float | None,
    ) -> None:
        if lap_time is None or now is None:
            return
        if self.lap_no is not None and laps < self.lap_no:
            self.reset()  # neue Session
        self.pit_lap |= in_pits
        if in_pits and speed < 0.5:
            self.stint_best, self.stint_best_time = [], None  # Stopp: neuer Stint
        # Position zwischen den Meldungen mit dem Tempo weiterschätzen
        if self._pos_seen is None or lap_dist != self._pos_seen:
            self._pos_seen = lap_dist
            self._pos_est = lap_dist
        elif self._t_seen is not None and 0 < now - self._t_seen < 1:
            self._pos_est += speed * (now - self._t_seen)
        self._t_seen = now
        pos = self._pos_est

        if self.lap_no != laps and lap_dist < 300:
            if (
                self.lap_no is not None
                and laps > self.lap_no
                and not self.pit_lap
                and len(self.raw) >= 10
                and last_lap
            ):
                done = self.raw + [(self.raw[-1][0] + MIN_STEP, last_lap)]
                self.last = done
                if self.stint_best_time is None or last_lap < self.stint_best_time:
                    self.stint_best, self.stint_best_time = done, last_lap
            self.raw = [(0.0, 0.0)]
            self.recording = True
            self.pit_lap = in_pits
            self.lap_no = laps
        if self.recording:
            prev = self.raw[-1][0] if self.raw else 0.0
            if pos - prev > TELEPORT:
                self.recording = False
                self.raw = []
            elif pos - prev >= MIN_STEP:
                self.raw.append((pos, lap_time))
        for key, ref in (("last", self.last), ("stint", self.stint_best)):
            t = interp(ref, pos)
            if t is None or not self.recording:
                self.delta[key] = None
                continue
            d = lap_time - t
            old = self.delta[key]
            self.delta[key] = d if old is None else old + SMOOTH * (d - old)
