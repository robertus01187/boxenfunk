"""Blockieren und Durchdrehen der Räder (LED-Leisten am Input-Graphen, nur LMU).

Rechenweg wie TinyPedal (GPLv3, ``module/module_wheels.py`` → ``calc_wheel_rotation`` und
``calculation.slip_ratio``): Aus Raddrehzahl (LMU ``mRotation``, rad/s, vorwärts negativ) und
Tempo wird je Achse der Radhalbmesser gelernt, aber nur, wenn beide Räder der Achse fast gleich
schnell drehen (geradeaus, kein Rutschen). Schlupf = Drehzahl × Halbmesser / Tempo − 1:
nahe −1 = Rad steht (blockiert), positiv = Rad dreht schneller als das Auto fährt (durchdrehen).

TinyPedal glättet den Halbmesser abhängig von der Beschleunigung. Die liefert Boxenfunk nicht
mit, deshalb wird die Längsbeschleunigung aus der Tempo-Änderung geschätzt.
"""

from __future__ import annotations

MIN_AXLE_ROT = 4.0  # rad/s (TinyPedal minimum_axle_rotation)
MAX_ROT_BIAS = 0.002  # Unterschied links/rechts (TinyPedal maximum_rotation_difference_*)
MIN_SPEED = 1.0  # m/s


def axle_rotation(left: float, right: float) -> float:
    """Drehzahl der Achse; drehen die Räder in verschiedene Richtungen, 0 (TinyPedal)."""
    if left >= 0 <= right or left <= 0 >= right:
        return (left + right) / 2
    return 0.0


def rotation_bias(axle: float, left: float, right: float) -> float:
    return abs((left - right) / axle) if axle else -1.0


def slip_ratio(rot: float, radius: float, speed: float) -> float:
    if speed > MIN_SPEED and radius > 0:
        return abs(rot) * radius / speed - 1
    return 0.0


class WheelSlip:
    """Lernt die Radhalbmesser und rechnet den Schlupf der vier Räder (VL, VR, HL, HR)."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.radius = [0.0, 0.0]  # vorne, hinten (Meter)
        self.slip = [0.0, 0.0, 0.0, 0.0]
        self._t: float | None = None
        self._v: float | None = None

    def update(self, rot: list[float] | None, speed: float, now: float | None) -> None:
        if not rot or len(rot) < 4 or now is None:
            self.slip = [0.0] * 4
            return
        if self._t is not None and now < self._t - 1:
            self.reset()
        dt = now - self._t if self._t is not None else 0.0
        accel = (speed - self._v) / dt if self._v is not None and dt > 0 else 0.0
        if self._t is not None and dt <= 0:
            return
        self._t, self._v = now, speed
        if speed >= MIN_SPEED:
            factor = 2 / max(abs(40 * accel), 20)
            for k, (lf, rt) in enumerate(((rot[0], rot[1]), (rot[2], rot[3]))):
                axle = axle_rotation(lf, rt)
                bias = rotation_bias(axle, lf, rt)
                if axle < -MIN_AXLE_ROT and 0 <= bias < MAX_ROT_BIAS:
                    raw = abs(speed / axle)
                    r = self.radius[k]
                    self.radius[k] = raw if r <= 0 else r + factor * (raw - r)
        self.slip = [slip_ratio(rot[i], self.radius[0 if i < 2 else 1], speed) for i in range(4)]

    def locked(self, threshold: float) -> list[bool]:
        """Welche Räder blockieren (Schlupf unter −Schwelle)."""
        return [s <= -threshold for s in self.slip]

    def spinning(self, threshold: float) -> list[bool]:
        """Welche Räder durchdrehen (Schlupf über Schwelle)."""
        return [s >= threshold for s in self.slip]
