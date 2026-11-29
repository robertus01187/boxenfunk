"""Schaltblitze (Rev-Lights): wie viele LEDs bei welcher Drehzahl leuchten.

Vorbild TinyPedal (GPLv3, ``widget/rpm_led.py``): Die LEDs füllen sich zwischen einer unteren
Drehzahl (``rpm_multiplier_low`` = 84 % der Höchstdrehzahl) und dem Schaltpunkt
(``rpm_multiplier_critical`` = 96 %) gleichmäßig auf. Ab dem Schaltpunkt blinkt die ganze
Reihe, aber nicht im höchsten Gang (dort kann man nicht mehr hochschalten). Bei
eingeschaltetem Boxen-Tempobegrenzer blinkt die Reihe in eigener Farbe.

Unterschied zu TinyPedal: iRacing meldet für jedes Auto, wo seine eigenen Schaltlichter
anfangen (``PlayerCarSLFirstRPM``), wo geschaltet werden soll (``…ShiftRPM``) und wann sie
blinken (``…BlinkRPM``). Sind diese Werte da, nimmt Boxenfunk sie, so passen die LEDs zum
Armaturenbrett im Auto. LMU kennt nur die Höchstdrehzahl, dort gilt TinyPedals Weg.

Farben: nach Roberts Vorlage (Stream-Bild vom 29.11.2026) acht Stufen je Seite von außen nach
innen grün → gelb → orange → rot.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# Von außen nach innen, aus dem Vorlagebild abgenommen (die letzten zwei sind dort aus,
# ergänzt bis Rot)
COLORS = (
    "#2be69b",
    "#6ce95a",
    "#96ec4a",
    "#bfe93c",
    "#d5d93e",
    "#e8b13f",
    "#f07a35",
    "#f03a3a",
)
LIMITER_COLOR = "#3d8bfd"
LOW = 0.84  # TinyPedal rpm_multiplier_low
SHIFT = 0.96  # TinyPedal rpm_multiplier_critical


@dataclass(frozen=True)
class RevState:
    lit: float  # Anteil der Reihe, der leuchtet (0–1)
    shift: bool  # Schaltpunkt erreicht: ganze Reihe blinkt
    limiter: bool  # Tempobegrenzer an: ganze Reihe blinkt in Begrenzer-Farbe


def rev_state(pl, start_pct: int | None = None) -> RevState:
    """Zustand der Schaltblitze für ``pl`` (PlayerState).

    ``start_pct``: eigene Startdrehzahl in % der Höchstdrehzahl (None = Spielwerte bzw. 84 %)."""
    if pl is None:
        return RevState(0.0, False, False)
    if pl.limiter:
        return RevState(1.0, False, True)
    rpm = pl.rpm or 0.0
    top = pl.rpm_max or 0.0
    first, shift, blink = pl.shift_first, pl.shift_rpm, pl.shift_blink
    if start_pct is None and first and shift and shift > first:
        lo, hi = first, shift
        flash = blink or shift
    else:
        if top <= 0:
            return RevState(0.0, False, False)
        lo = top * (start_pct / 100 if start_pct is not None else LOW)
        hi = top * SHIFT
        flash = hi
        if hi <= lo:
            hi = lo + 1.0
    lit = max(0.0, min(1.0, (rpm - lo) / (hi - lo)))
    top_gear = pl.gear_max is not None and pl.gear >= pl.gear_max
    return RevState(lit, rpm >= flash and not top_gear and pl.gear > 0, False)


def led_color(i: int, n: int) -> str:
    """Farbe der LED ``i`` (0 = außen) bei ``n`` LEDs je Seite: die acht Stufen der Vorlage
    werden gleichmäßig auf ``n`` verteilt."""
    if n <= 1:
        return COLORS[-1]
    k = round(i * (len(COLORS) - 1) / (n - 1))
    return COLORS[max(0, min(len(COLORS) - 1, k))]


def lit_count(state: RevState, n: int) -> int:
    """Wie viele LEDs einer Seite leuchten (von außen gezählt)."""
    if state.shift or state.limiter:
        return n
    # Wie TinyPedal: LED ``i`` leuchtet, sobald der gefüllte Anteil über ihren Anfang kommt
    return min(n, math.ceil(state.lit * n - 1e-9))
