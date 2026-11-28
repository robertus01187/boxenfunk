"""Kleine Live-Vorschau der Positionswechsel-Animation im Einstellungsfenster.

Zeigt erfundene Autos im Stil von Standings bzw. Relative, die alle paar Sekunden Plätze
tauschen. Rechnet mit demselben ``RowAnimator`` wie die echten Overlays.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QRectF, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from boxenfunk.overlay.anim import RowAnimator, y_at
from boxenfunk.overlay.base import (
    ME_BAR,
    ME_BG,
    REL_ME_BAR,
    REL_ME_BG,
    RIGHT,
    ROW_A,
    ROW_B,
    WHITE,
    ov_font,
    text,
)
from boxenfunk.overlay.widgets import paint_glow

CARS = {
    "a": ("7", "M. Weber"),
    "b": ("21", "L. Fischer"),
    "me": ("397", "Du"),
    "c": ("44", "T. Becker"),
    "d": ("12", "J. Wagner"),
    "e": ("88", "S. Hoffmann"),
    "f": ("5", "K. Schulz"),
}

# Abläufe: Reihenfolge der Zeilen von oben nach unten, dazu der Platz je Auto
STANDINGS_STEPS = (
    ["a", "b", "me", "c", "d", "e"],
    ["a", "b", "c", "me", "d", "e"],  # Becker überholt dich
    ["b", "a", "c", "me", "d", "e"],  # vorne: Fischer an Weber vorbei
    ["b", "a", "me", "c", "d", "e"],  # du holst dir den Platz zurück
    ["b", "a", "me", "e", "c", "d"],  # Hoffmann springt zwei Plätze nach vorn
    ["a", "b", "me", "c", "d", "e"],
)
# Relative: du bleibst in der Mitte, die anderen ziehen vorbei
RELATIVE_STEPS = (
    (["a", "b", "me", "c", "d"], {"a": 3, "b": 4, "me": 5, "c": 6, "d": 7}),
    (["f", "a", "me", "b", "c"], {"f": 2, "a": 3, "me": 4, "b": 5, "c": 6}),  # du an Fischer vorbei
    (["f", "a", "me", "c", "b"], {"f": 2, "a": 3, "me": 4, "c": 5, "b": 6}),  # Becker an Fischer
    (["a", "c", "me", "b", "d"], {"a": 3, "c": 4, "me": 5, "b": 6, "d": 7}),  # Becker an dir vorbei
    (["a", "b", "me", "c", "d"], {"a": 3, "b": 4, "me": 5, "c": 6, "d": 7}),
)
STEP_SECONDS = 2.4


class AnimPreview(QWidget):
    def __init__(self, style: str = "standings", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.style = style
        self.anim = RowAnimator()
        self.step = 0
        n = 6 if style == "standings" else 5
        self.rh = 22.0
        self.setFixedHeight(int(self.rh * n + 12))
        self.setMinimumWidth(260)
        self._paint_timer = QTimer(self)
        self._paint_timer.setInterval(16)
        self._paint_timer.timeout.connect(self.update)
        self._step_timer = QTimer(self)
        self._step_timer.setInterval(int(STEP_SECONDS * 1000))
        self._step_timer.timeout.connect(self.next_step)

    def configure(self, kind: str, tempo: str) -> None:
        self.anim.configure(kind, tempo)
        self.update()

    def showEvent(self, e) -> None:  # noqa: N802 (Qt-Name)
        self._paint_timer.start()
        self._step_timer.start()
        super().showEvent(e)

    def hideEvent(self, e) -> None:  # noqa: N802
        self._paint_timer.stop()
        self._step_timer.stop()
        super().hideEvent(e)

    def next_step(self) -> None:
        steps = STANDINGS_STEPS if self.style == "standings" else RELATIVE_STEPS
        self.step = (self.step + 1) % len(steps)
        self.update()

    def _order(self) -> tuple[list[str], dict[str, int]]:
        if self.style == "standings":
            order = STANDINGS_STEPS[self.step % len(STANDINGS_STEPS)]
            return order, {k: i + 1 for i, k in enumerate(order)}
        order, pos = RELATIVE_STEPS[self.step % len(RELATIVE_STEPS)]
        return order, pos

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, rh = float(self.width()), self.rh
        p.fillRect(self.rect(), QColor(12, 16, 22))
        order, pos = self._order()
        top = 6.0
        ys = [top + i * rh for i in range(len(order))]
        for i, y in enumerate(ys):
            p.fillRect(QRectF(0, y, w, rh), ROW_A if i % 2 == 0 else ROW_B)
        p.save()
        p.setClipRect(QRectF(0, top, w, rh * len(order)))
        for d in self.anim.frame(order, time.monotonic(), [pos[k] for k in order]):
            y = y_at(ys, d.index, rh)
            slot = order.index(d.key)
            p.setOpacity(d.alpha)
            self._row(p, d.key, pos[d.key], slot, y, w)
            paint_glow(p, QRectF(0, y, w, rh), d.glow)
            p.setOpacity(1.0)
        p.restore()
        p.end()

    def _row(self, p: QPainter, key: str, place: int, slot: int, y: float, w: float) -> None:
        rh = self.rh
        fs = 13.0
        num, name = CARS[key]
        me = key == "me"
        if self.style == "standings":
            bg = ME_BG if me else (ROW_A if slot % 2 == 0 else ROW_B)
            bar = ME_BAR
        else:
            bg = REL_ME_BG if me else (ROW_A if slot % 2 == 0 else ROW_B)
            bar = REL_ME_BAR
        p.fillRect(QRectF(0, y, w, rh), bg)
        if me:
            p.fillRect(QRectF(0, y, 4, rh), bar)
        p.setFont(ov_font(fs))
        text(p, 0, y, 2.2 * fs, rh, str(place), WHITE, RIGHT)
        p.setFont(ov_font(fs, 600, italic=True))
        text(p, 2.5 * fs, y, 3.0 * fs, rh, f"#{num}", WHITE, RIGHT)
        p.setFont(ov_font(fs))
        text(p, 6.0 * fs, y, w - 10 * fs, rh, name, WHITE)
        if self.style == "relative":
            order, _ = self._order()
            gap = 0.0 if me else (slot - order.index("me")) * 1.3
            s = "0.0" if me else f"{gap:+.1f}".replace("-", "−")
            text(p, 0, y, w - 8, rh, s, WHITE, RIGHT)
        else:
            text(
                p, 0, y, w - 8, rh, "" if place == 1 else f"+{(place - 1) * 2.4:.1f}", WHITE, RIGHT
            )
