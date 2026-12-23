"""Eigenes Delta zu einer gespeicherten Runde (letzte Runde, Stint, Session, Optimal, Feld).

LMU liefert nur das Delta zur eigenen Bestzeit (``mDeltaBest``). Für andere Vergleiche zeichnet
Boxenfunk wie TinyPedal (GPLv3, ``module/module_delta.py``) jede Runde als Liste
(Meter seit Start/Ziel, Rundenzeit) auf. Delta = jetzige Rundenzeit − Zeit der Vergleichsrunde
an derselben Stelle (dazwischen geradlinig gerechnet). Zwischen zwei Positionsmeldungen
(LMU: 5-mal pro Sekunde) wird die Position wie bei TinyPedal mit dem Tempo weitergeschätzt.
Runden mit Boxenbesuch werden nicht gespeichert.

Optimale Runde: aus allen gespeicherten Runden je Sektor der schnellste Abschnitt, zu einer
Runde zusammengesetzt (wie die „theoretische Bestzeit“ bei TinyPedal ``module_sectors``).
Sektorgrenzen kommen vom Spiel (LMU ``mSector``), sonst Drittel der Strecke.

Beste im Feld: Boxenfunk zeichnet auch die Runden der anderen Autos deiner Klasse auf
(Meter seit Start/Ziel, Zeit seit Start/Ziel) und vergleicht mit der schnellsten davon.
"""

from __future__ import annotations

from bisect import bisect_left
from operator import itemgetter

MIN_STEP = 10.0  # m zwischen zwei Messpunkten (TinyPedal minimum_delta_distance)
TELEPORT = 100.0  # m Sprung = zurückgesetzt, Runde verwerfen
SMOOTH = 0.35  # Glättung (Anteil des neuen Werts)
KEEP_LAPS = 60  # so viele saubere Runden merken (für die optimale Runde)
REFS = ("last", "stint", "session", "optimal", "field")


def interp(trace: list[tuple[float, float]], dist: float) -> float | None:
    """Zeit der gespeicherten Runde an der Stelle ``dist``."""
    if len(trace) < 2:
        return None
    i = bisect_left(trace, dist, key=itemgetter(0))
    if i <= 0:
        return trace[0][1]
    if i >= len(trace):
        return trace[-1][1]
    (d0, t0), (d1, t1) = trace[i - 1], trace[i]
    if d1 <= d0:
        return t0
    return t0 + (t1 - t0) * (dist - d0) / (d1 - d0)


def sector_gains(
    own: list[tuple[float, float]], ref: list[tuple[float, float]], bounds: list[float]
) -> list[float | None]:
    """Je Sektor: wie viel ich gegenüber ``ref`` gewonnen (negativ) oder verloren habe.

    Abgeschlossene Sektoren an ihren Grenzen, der laufende bis zur jetzigen Stelle."""
    if len(ref) < 2 or len(own) < 2:
        return [None, None, None]
    pos, now = own[-1]
    edges = [0.0, *bounds]
    out: list[float | None] = []
    prev = 0.0
    for k in range(3):
        if pos <= edges[k]:
            out.append(None)
            continue
        end = edges[k + 1] if k < 2 else None
        at, mine = (end, interp(own, end)) if end is not None and pos >= end else (pos, now)
        theirs = interp(ref, at)
        if mine is None or theirs is None:
            out.append(None)
            continue
        d = mine - theirs
        out.append(d - prev)
        prev = d
    return out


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
        self.session_best: list[tuple[float, float]] = []
        self.session_best_time: float | None = None
        self.laps: list[list[tuple[float, float]]] = []  # saubere Runden (für Optimal)
        self.optimal: list[tuple[float, float]] = []
        self.optimal_time: float | None = None
        self.field_trace: list[tuple[float, float]] = []
        self.field_time: float | None = None
        self.track_length = 0.0
        self.bounds: list[float | None] = [None, None]  # Ende Sektor 1 und 2 in Metern
        self._sector: int | None = None
        self.delta: dict[str, float | None] = {k: None for k in REFS}

    def sector_bounds(self) -> list[float]:
        """Ende Sektor 1 und 2 (Meter). Ohne Angabe vom Spiel: Drittel der Strecke."""
        L = self.track_length or (self.raw[-1][0] if self.raw else 0.0)
        out = []
        for i, b in enumerate(self.bounds):
            out.append(b if b is not None else L * (i + 1) / 3)
        return out

    def note_sector(self, sector: int | None, lap_dist: float) -> None:
        """Sektorwechsel des eigenen Autos merken (daraus die Sektorgrenzen)."""
        if sector is None:
            return
        if self._sector == 1 and sector == 2:
            self.bounds[0] = lap_dist
        elif self._sector == 2 and sector == 3:
            self.bounds[1] = lap_dist
        self._sector = sector

    def ref(self, mode: str) -> tuple[list[tuple[float, float]], float | None]:
        """(Vergleichsrunde, ihre Zeit) für ``mode``; „best“ = beste gespeicherte Runde."""
        if mode == "last":
            return self.last, (self.last[-1][1] if self.last else None)
        if mode == "stint":
            return self.stint_best, self.stint_best_time
        if mode == "optimal":
            return self.optimal, self.optimal_time
        if mode == "field":
            return self.field_trace, self.field_time
        return self.session_best, self.session_best_time

    def sectors(self, mode: str, own: list[tuple[float, float]] | None = None):
        """Gewinn/Verlust je Sektor der laufenden Runde gegen ``mode`` (Sekunden, negativ =
        schneller). Noch nicht erreichte Sektoren sind ``None``. ``own``: eigene laufende
        Runde in derselben Zeitbasis wie die Vergleichsrunde (Standard: eigene Aufzeichnung)."""
        ref, _ = self.ref(mode)
        own = self.raw if own is None else own
        if not self.recording:
            return [None, None, None]
        return sector_gains(own, ref, self.sector_bounds())

    def _rebuild_optimal(self) -> None:
        """Je Sektor den schnellsten Abschnitt aus den gespeicherten Runden zusammensetzen."""
        if not self.laps:
            self.optimal, self.optimal_time = [], None
            return
        b = self.sector_bounds()
        best: list[tuple[float, list[tuple[float, float]]] | None] = [None, None, None]
        for lap in self.laps:
            edges = [0.0, *b, lap[-1][0]]
            for k in range(3):
                t0, t1 = interp(lap, edges[k]), interp(lap, edges[k + 1])
                if t0 is None or t1 is None or t1 <= t0:
                    continue
                if best[k] is None or t1 - t0 < best[k][0]:
                    seg = [(edges[k], 0.0)]
                    seg += [(d, t - t0) for d, t in lap if edges[k] < d < edges[k + 1]]
                    seg.append((edges[k + 1], t1 - t0))
                    best[k] = (t1 - t0, seg)
        if any(x is None for x in best):
            self.optimal, self.optimal_time = [], None
            return
        trace: list[tuple[float, float]] = []
        off = 0.0
        for seg_time, seg in best:  # type: ignore[misc]
            trace += [(d, t + off) for d, t in (seg if not trace else seg[1:])]
            off += seg_time
        self.optimal, self.optimal_time = trace, off

    def set_field(self, trace: list[tuple[float, float]], lap_time: float | None) -> None:
        self.field_trace, self.field_time = trace, lap_time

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

        if self.lap_no is not None and laps > self.lap_no and lap_time > 20 and lap_dist < 300:
            # iRacing zählt die Runde etwas vor der Zeitmesslinie weiter, die Rundenzeit läuft
            # dann noch bis zur Linie: warten, bis sie wieder bei 0 anfängt
            for k in REFS:
                self.delta[k] = None
            return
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
                if self.session_best_time is None or last_lap < self.session_best_time:
                    self.session_best, self.session_best_time = done, last_lap
                self.laps = (self.laps + [done])[-KEEP_LAPS:]
                if self.session_best and self.session_best not in self.laps:
                    self.laps.insert(0, self.session_best)
                self._rebuild_optimal()
            # Erst ein Stück nach der Linie gemeldet (iRacing): ab hier weiter aufzeichnen
            self.raw = [(0.0, 0.0)] + ([(pos, lap_time)] if pos >= MIN_STEP else [])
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
        for key in REFS:
            ref, _ = self.ref(key)
            t = interp(ref, pos)
            if t is None or not self.recording:
                self.delta[key] = None
                continue
            d = lap_time - t
            old = self.delta[key]
            self.delta[key] = d if old is None else old + SMOOTH * (d - old)


class FieldBest:
    """Schnellste Runde der eigenen Klasse, die Boxenfunk mitbekommen hat, als Verlauf.

    Für jedes Auto der Klasse wird die laufende Runde als (Meter, Zeit seit Start/Ziel)
    aufgezeichnet. Die Zeit läuft ab dem Überqueren der Linie, das zwischen zwei Meldungen
    geradlinig geschätzt wird (so geht es in LMU und iRacing gleich). Am Ende einer Runde ohne
    Boxenbesuch gilt die vom Spiel gemeldete Rundenzeit; ist sie die schnellste, wird die
    Runde zur Vergleichsrunde.
    """

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.cur: dict[str, dict] = {}
        self.trace: list[tuple[float, float]] = []
        self.time: float | None = None
        self.car_id: str | None = None
        self._session: tuple | None = None
        self._t: float | None = None

    def update(self, st) -> None:
        me = st.player_car()
        if me is None:
            return
        sess = (st.session_kind, st.session_no, st.track)
        now = st.session_time
        if sess != self._session or (self._t is not None and now < self._t - 1):
            self.reset()
            self._session = sess
        if self._t == now:
            return
        self._t = now
        L = st.track_length or 0.0
        if L <= 0:
            return
        for c in st.cars:
            if c.car_class != me.car_class:
                continue
            r = self.cur.get(c.car_id)
            if r is None:
                self.cur[c.car_id] = {
                    "laps": c.laps,
                    "d": c.lap_dist,
                    "t": now,
                    "start": None,
                    "pts": [],
                    "pit": True,
                }
                continue
            if c.laps != r["laps"]:
                # Linie überquert: Zeitpunkt zwischen letzter und jetziger Meldung schätzen
                before = max(L - r["d"], 0.0)
                frac = before / (before + max(c.lap_dist, 0.0)) if before + c.lap_dist > 0 else 0.0
                cross = r["t"] + frac * (now - r["t"])
                if (
                    c.laps == r["laps"] + 1
                    and r["start"] is not None
                    and not r["pit"]
                    and c.last_lap
                    and len(r["pts"]) >= 10
                    and r["pts"][-1][0] > L * 0.9
                    and (self.time is None or c.last_lap < self.time)
                ):
                    self.trace = r["pts"] + [(L, c.last_lap)]
                    self.time = c.last_lap
                    self.car_id = c.car_id
                r.update(laps=c.laps, start=cross, pts=[(0.0, 0.0)], pit=c.in_pits)
            r["pit"] = r["pit"] or c.in_pits
            if r["start"] is not None:
                pts = r["pts"]
                if c.lap_dist - pts[-1][0] > TELEPORT * 5 or c.lap_dist < pts[-1][0] - TELEPORT:
                    r["start"] = None  # Sprung (zurückgesetzt, Box): Runde verwerfen
                elif c.lap_dist - pts[-1][0] >= MIN_STEP:
                    pts.append((c.lap_dist, now - r["start"]))
            r["d"], r["t"] = c.lap_dist, now

    def own(self, car_id: str | None) -> list[tuple[float, float]]:
        """Laufende Runde dieses Autos, gemessen wie die Feld-Runden (gleiche Zeitbasis)."""
        r = self.cur.get(car_id or "")
        return r["pts"] if r and r["start"] is not None else []

    def delta_for(self, car_id: str | None) -> float | None:
        """Abstand des Autos zur schnellsten Feld-Runde an seiner jetzigen Stelle."""
        pts = self.own(car_id)
        if len(pts) < 2 or len(self.trace) < 2:
            return None
        ref = interp(self.trace, pts[-1][0])
        return None if ref is None else pts[-1][1] - ref
