"""Sektorzeiten der eigenen Runden und einer Vergleichsrunde, mit beliebig vielen Sektoren.

Vorbild TinyPedal (GPLv3, ``module/module_sectors.py`` / ``widget/sectors.py``): Sektorzeit =
Rundenzeit beim Verlassen des Sektors minus Rundenzeit beim Hineinfahren, verglichen mit der
Bestrunde. TinyPedal nutzt die drei Sektoren von LMU/rF2. iRacing kennt mehr Abschnitte
(``SplitTimeInfo``, z. B. 10 auf der Nordschleife), deshalb rechnet Boxenfunk die Zeiten aus
der eigenen aufgezeichneten Runde (``core.delta.DeltaTrace``: Meter → Rundenzeit) an den
Sektorgrenzen aus. Die Vergleichsrunde ist genauso aufgezeichnet (eigene Bestzeit, optimale
Runde oder die schnellste Runde deiner Klasse in der Session aus ``core.delta.FieldBest``).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from boxenfunk.core.delta import interp


@dataclass(frozen=True)
class SectorTime:
    lap: int  # Runde (Zähler des Spiels)
    sector: int  # 1 … N
    time: float  # Sekunden


def sector_edges(starts: list[float], track_length: float, fallback: list[float]) -> list[float]:
    """Sektor-Enden in Metern ohne das Rundenende. ``starts``: Anfang je Sektor als Anteil
    (iRacing); leer = ``fallback`` (LMU: zwei Grenzen aus dem Sektorwechsel des Autos)."""
    if len(starts) >= 2 and track_length > 0:
        return [p * track_length for p in starts[1:]]
    return list(fallback)


def split(trace: list[tuple[float, float]], edges: list[float], lap_time: float | None):
    """Sektorzeiten einer ganzen aufgezeichneten Runde (None, wo es nicht geht)."""
    if len(trace) < 2:
        return [None] * (len(edges) + 1)
    pts = [0.0, *edges]
    times = [interp(trace, d) for d in pts]
    end = lap_time if lap_time else trace[-1][1]
    out: list[float | None] = []
    for k in range(len(pts)):
        t0 = times[k]
        t1 = times[k + 1] if k + 1 < len(pts) else end
        out.append(t1 - t0 if t0 is not None and t1 is not None and t1 > t0 else None)
    return out


class SectorLog:
    """Merkt sich die zuletzt gefahrenen Sektoren (neueste zuerst)."""

    def __init__(self, keep: int = 40) -> None:
        self.keep = keep
        self.reset()

    def reset(self) -> None:
        self.history: deque[SectorTime] = deque(maxlen=self.keep)
        self._seen: set[tuple[int, int]] = set()

    def _add(self, lap: int, k: int, t: float) -> None:
        if (lap, k) in self._seen or not 0 < t < 3600:
            return
        self._seen.add((lap, k))
        self.history.appendleft(SectorTime(lap, k, t))

    def running(self, lap: int, raw: list[tuple[float, float]], edges: list[float]) -> None:
        """Laufende Runde: jeden Sektor eintragen, sobald seine Grenze überfahren ist."""
        if len(raw) < 2:
            return
        pos = raw[-1][0]
        prev = 0.0
        for k, end in enumerate(edges):
            if pos < end:
                break
            t0, t1 = interp(raw, prev), interp(raw, end)
            if t0 is not None and t1 is not None:
                self._add(lap, k + 1, t1 - t0)
            prev = end

    def finished(
        self, lap: int, raw: list[tuple[float, float]], edges: list[float], lap_time: float
    ) -> None:
        """Runde zu Ende: fehlende Sektoren und den letzten (bis zur Linie) eintragen."""
        if len(raw) < 2:
            return
        for k, t in enumerate(split(raw, edges, lap_time)):
            if t is not None:
                self._add(lap, k + 1, t)
