"""Animationen für Positionswechsel in Standings und Relative.

TinyPedal hat dafür keine Animation: dort bekommt jede feste Zeile beim nächsten Takt einfach
den neuen Inhalt (wie „Aus“ hier). Boxenfunk baut darauf auf: die Zeilen bleiben feste Plätze
(Index 0, 1, 2 …), und dieser Rechner sagt beim Zeichnen nur, wo ein Auto gerade *zu sehen*
ist. Gerechnet wird in Zeilen statt Pixeln, damit Größe ändern keine Animation auslöst.

Arten:
- ``aus``: sofort tauschen (wie TinyPedal)
- ``gleiten``: die Zeilen gleiten an ihren neuen Platz
- ``leuchten``: gleiten und kurz grün (Platz gewonnen) oder rot (verloren) aufleuchten
- ``ueberblenden``: am alten Platz ausblenden, am neuen einblenden
"""

from __future__ import annotations

from collections.abc import Hashable, Sequence
from dataclasses import dataclass

KINDS = (
    ("aus", "Aus (sofort tauschen)"),
    ("gleiten", "Gleiten"),
    ("leuchten", "Gleiten + Aufleuchten"),
    ("ueberblenden", "Überblenden"),
)
TEMPOS = (("schnell", "Schnell"), ("normal", "Normal"), ("langsam", "Langsam"))
DURATION = {"schnell": 0.35, "normal": 0.6, "langsam": 1.0}
GLOW_TIME = 1.6  # so lange leuchtet eine Zeile nach (Sekunden)
DEFAULT = {"art": "gleiten", "tempo": "normal"}


def ease(t: float) -> float:
    """Langsam los, schnell, langsam ankommen."""
    t = max(0.0, min(1.0, t))
    return 4 * t**3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


@dataclass
class Draw:
    """Eine Zeile, wie sie in diesem Moment gezeichnet wird."""

    key: Hashable
    index: float  # Zeilenplatz, auch Zwischenwerte beim Gleiten
    alpha: float = 1.0  # Deckkraft 0–1
    glow: float = 0.0  # >0 grün (gewonnen), <0 rot (verloren), Stärke 0–1
    moving: bool = False


@dataclass
class _Track:
    start: float
    target: int
    t0: float
    fade_in: bool = False


class RowAnimator:
    def __init__(self, kind: str = DEFAULT["art"], tempo: str = DEFAULT["tempo"]) -> None:
        self.kind = kind
        self.tempo = tempo
        self._tracks: dict[Hashable, _Track] = {}
        self._pos: dict[Hashable, int] = {}
        self._glow: dict[Hashable, tuple[int, float]] = {}  # key -> (Richtung, Startzeit)

    @property
    def duration(self) -> float:
        return DURATION.get(self.tempo, DURATION["normal"])

    def configure(self, kind: str, tempo: str) -> None:
        self.kind = kind if kind in dict(KINDS) else DEFAULT["art"]
        self.tempo = tempo if tempo in DURATION else DEFAULT["tempo"]

    def reset(self) -> None:
        self._tracks.clear()
        self._pos.clear()
        self._glow.clear()

    def _progress(self, tr: _Track, now: float) -> float:
        return ease((now - tr.t0) / self.duration)

    def _shown_at(self, tr: _Track, now: float) -> float:
        return tr.start + (tr.target - tr.start) * self._progress(tr, now)

    def frame(
        self,
        keys: Sequence[Hashable],
        now: float,
        positions: Sequence[int] | None = None,
    ) -> list[Draw]:
        """Zeilen in Zielreihenfolge (``keys``) → was jetzt wo zu sehen ist.

        ``positions`` (Platz je Auto) entscheidet beim Aufleuchten, ob grün oder rot. Die
        Rückgabe ist so sortiert, dass sich bewegende Zeilen oben liegen (zuletzt zeichnen),
        Aufsteiger ganz oben.
        """
        first = not self._tracks
        animate = self.kind != "aus"
        tracks: dict[Hashable, _Track] = {}
        for i, key in enumerate(keys):
            tr = self._tracks.get(key)
            if tr is None:
                tr = _Track(i, i, now - self.duration, fade_in=animate and not first)
                if tr.fade_in:
                    tr.t0 = now
            elif tr.target != i:
                if not animate:
                    tr = _Track(i, i, now - self.duration)
                elif self.kind == "ueberblenden":
                    tr = _Track(tr.target, i, now)  # vom bisherigen Platz aus überblenden
                else:
                    tr = _Track(self._shown_at(tr, now), i, now)  # weich umlenken
            tracks[key] = tr
        self._tracks = tracks

        if positions is not None:
            for key, pos in zip(keys, positions, strict=False):
                old = self._pos.get(key)
                if old is not None and pos and old and pos != old:
                    self._glow[key] = (1 if pos < old else -1, now)
                self._pos[key] = pos
            for key in list(self._pos):
                if key not in tracks:
                    self._pos.pop(key, None)
        for key in list(self._glow):
            if key not in tracks or now - self._glow[key][1] > GLOW_TIME:
                self._glow.pop(key)

        out: list[Draw] = []
        for key, tr in tracks.items():
            e = self._progress(tr, now)
            glow = 0.0
            if self.kind == "leuchten" and key in self._glow:
                sign, g0 = self._glow[key]
                glow = sign * max(0.0, 1 - (now - g0) / GLOW_TIME)
            if tr.fade_in and e < 1:
                out.append(Draw(key, tr.target, alpha=e, glow=glow))
            elif e >= 1 or tr.start == tr.target:
                out.append(Draw(key, tr.target, glow=glow))
            elif self.kind == "ueberblenden":
                out.append(Draw(key, tr.start, alpha=1 - e, moving=True))
                out.append(Draw(key, tr.target, alpha=e, glow=glow, moving=True))
            else:
                out.append(Draw(key, self._shown_at(tr, now), glow=glow, moving=True))

        # Ruhende zuerst, dann Absteiger, Aufsteiger zuletzt (liegen oben)
        def order(d: Draw) -> int:
            if not d.moving:
                return 0
            tr = tracks[d.key]
            return 2 if tr.target < tr.start else 1

        out.sort(key=order)
        return out

    def active(self, now: float) -> bool:
        """Läuft gerade etwas? Dann muss öfter neu gezeichnet werden."""
        if self.kind == "aus":
            return False
        if any(now - tr.t0 < self.duration for tr in self._tracks.values()):
            return True
        return self.kind == "leuchten" and any(
            now - g0 < GLOW_TIME for _, g0 in self._glow.values()
        )


def y_at(ys: Sequence[float], index: float, step: float) -> float:
    """Pixelhöhe für einen (auch halben) Zeilenplatz; ``ys`` = Oberkante jeder Zeile."""
    if not ys:
        return 0.0
    if index <= 0:
        return ys[0] + index * step
    last = len(ys) - 1
    if index >= last:
        return ys[last] + (index - last) * step
    i = int(index)
    f = index - i
    return ys[i] + (ys[i + 1] - ys[i]) * f
