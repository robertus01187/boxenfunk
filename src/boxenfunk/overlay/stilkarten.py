"""Style-Auswahl mit Bildern: je Style eine Karte, gezeichnet mit den echten Widgets.

Die Bilder entstehen erst, wenn die Seite „Einstellungen“ zum ersten Mal zu sehen ist, damit
der Programmstart nicht darauf wartet.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QButtonGroup, QGridLayout, QToolButton, QWidget

from boxenfunk.overlay import style

SIZE = QSize(376, 183)


def previews(keys: tuple[str, ...], ratio: float = 1.0) -> dict[str, QPixmap]:
    """Ein Bild je Style: Relative, Standings-Ausschnitt und VE & Sprit vor einer Strecke."""
    from boxenfunk.overlay.demo import DemoRace
    from boxenfunk.overlay.widgets import EnergyOverlay, Logos, RelativeOverlay, StandingsOverlay

    demo = DemoRace()
    logos = Logos(None)
    before = style.current.key
    out: dict[str, QPixmap] = {}
    try:
        for key in keys:
            style.apply_style(key)
            rel = RelativeOverlay(0.62 * ratio, logos)
            rel.opts["kopf_bausteine"] = ["air", "track"]
            stand = StandingsOverlay(0.5 * ratio, logos)
            stand.opts.update(spalten=["pos", "num", "name", "gap"], kopf=False, andere_top=3)
            stand.opts.update(top=0, um_mich=0)
            energy = EnergyOverlay(0.42 * ratio)
            energy.opts["bausteine"] = ["ve", "fuel", "plus1"]
            pm = QPixmap(SIZE * ratio)
            w, h = pm.width(), pm.height()
            g = QLinearGradient(QPointF(0, 0), QPointF(w, h))
            for at, c in ((0.0, "#7f98ad"), (0.45, "#5d6a5f"), (1.0, "#3b4048")):
                g.setColorAt(at, QColor(c))
            for o in (rel, stand, energy):
                o.set_data(demo.state, demo.tracker)
            p = QPainter(pm)
            p.fillRect(QRectF(0, 0, w, h), g)
            pad = 10 * ratio
            p.drawPixmap(QPointF(pad, pad), rel.grab())
            x = rel.width() + 2 * pad
            p.drawPixmap(QPointF(x, pad), energy.grab())
            p.drawPixmap(QPointF(x, energy.height() + 2 * pad), stand.grab())
            p.end()
            pm.setDevicePixelRatio(ratio)
            out[key] = pm
            for o in (rel, stand, energy):
                o.deleteLater()
    finally:
        style.apply_style(before)
    return out


class StyleCards(QWidget):
    chosen = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.cards: dict[str, QToolButton] = {}
        self._drawn = False
        lay = QGridLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        group = QButtonGroup(self)
        for n, key in enumerate(style.ORDER):
            st = style.STYLES[key]
            b = QToolButton()
            b.setObjectName("stylecard")
            b.setCheckable(True)
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            b.setIconSize(SIZE)
            b.setText(f"{st.name} · {st.hint}")
            b.clicked.connect(lambda _on=False, k=key: self.chosen.emit(k))
            group.addButton(b)
            lay.addWidget(b, n // 2, n % 2)
            self.cards[key] = b
        lay.setColumnStretch(2, 1)

    def select(self, key: str) -> None:
        self.cards[style.get(key).key].setChecked(True)

    def showEvent(self, e) -> None:  # noqa: N802 (Qt-Name)
        super().showEvent(e)
        if self._drawn:
            return
        self._drawn = True
        for key, pm in previews(style.ORDER, self.devicePixelRatioF()).items():
            self.cards[key].setIcon(QIcon(pm))
