"""Einstellfenster je Widget („Bearbeiten“ auf der Kachel im Startfenster).

Aufbau nach den Entwürfen aus dem Design-Thread (design/*-einstellungen.html): oben Reiter
(Allgemein, Kopfzeile, Fahrerzeile, …), darin die Einstellungen, rechts eine Vorschau mit
erfundenen Beispieldaten (overlay/demo.py), die jede Änderung sofort zeigt. Auf dem Bildschirm
ändert sich das Widget gleichzeitig mit.

Welche Einstellungen es gibt, steht beim Widget selbst (``OPTIONS`` in overlay/widgets.py);
dieses Modul baut daraus nur die Bedienelemente.
"""

from __future__ import annotations

import math
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QMimeData, QPoint, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QDrag, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from boxenfunk.overlay.base import Overlay
from boxenfunk.overlay.options import AUTO_BY, Opt

if TYPE_CHECKING:
    from boxenfunk.overlay.controller import Controller

DIALOG_STYLE = """
QLabel#chip { background:#111418; color:#ffffff; border:1px solid rgba(255,255,255,51); border-radius:3px;
  padding:3px 7px; font-weight:600; font-size:13px; }
QLabel#chip:hover { border-color:#9cc2ff; }
QLabel#chip[na="true"] { color:rgba(255,255,255,90); }
QLabel#chip[dragging="true"] { color:rgba(255,255,255,102); border-style:dashed; }
QFrame#chippool { border:1.5px dashed rgba(255,255,255,170); border-radius:3px; background:transparent; }
QFrame#chipact { border:1px solid #3a3f48; border-radius:3px; background:#121417; }
QFrame#chippool[over="true"], QFrame#chipact[over="true"] { background:rgba(255,255,255,34); }
QLabel#chipempty { color:rgba(255,255,255,170); font-size:11px; font-weight:700; background:transparent; }
QLabel#chiplabel { color:#c9ced6; font-size:12px; }
QDoubleSpinBox { background:#121417; border:1px solid #3a3f48; border-radius:4px; padding:5px 8px; }
QLabel#sub { color:#ffb21e; font-weight:700; font-size:12px; margin-top:8px; }
QLabel#auto { font-size:10px; font-weight:700; background:#3ddc54; color:#06240b; border-radius:3px;
  padding:1px 5px; }
QPushButton#swatch { min-width:46px; max-width:46px; min-height:20px; padding:2px; }
QPushButton#tiny { padding:2px 7px; font-size:12px; }
QFrame#prevbox { background:#16181c; border:1px solid #3a3f48; border-radius:6px; }
QFrame#prevbox QLabel { background:transparent; }
"""


CHIP_MIME = "application/x-boxenfunk-baustein"


class FlowLayout(QLayout):
    """Ordnet Bausteine nebeneinander an und bricht in die nächste Zeile um (Qt-Beispiel)."""

    def __init__(self, parent: QWidget | None = None, gap: int = 4) -> None:
        super().__init__(parent)
        self._items: list = []
        self._gap = gap
        self.setContentsMargins(5, 5, 5, 5)

    def addItem(self, item) -> None:  # noqa: N802
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, i: int):  # noqa: N802
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i: int):  # noqa: N802
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, w: int) -> int:  # noqa: N802
        return self._place(QRect(0, 0, w, 0), move=False)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._place(rect, move=True)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802
        size = QSize(60, 30)
        for it in self._items:
            size = size.expandedTo(it.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _place(self, rect: QRect, move: bool) -> int:
        m = self.contentsMargins()
        r = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line = r.x(), r.y(), 0
        for it in self._items:
            hint = it.sizeHint()
            if x + hint.width() > r.right() and line > 0:
                x, y, line = r.x(), y + line + self._gap, 0
            if move:
                it.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self._gap
            line = max(line, hint.height())
        return max(30, y + line - rect.y() + m.bottom())


class Chip(QLabel):
    """Ein Baustein: mit der Maus ziehen, Doppelklick = ein/aus."""

    def __init__(self, board: ChipBoard, key: str, name: str, tip: str) -> None:
        super().__init__(name)
        self.board = board
        self.key = key
        self.setObjectName("chip")
        self.setToolTip(f"{tip} (Doppelklick = ein/aus)" if tip else "Doppelklick = ein/aus")
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._press: QPoint | None = None

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self._press = e.position().toPoint()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self._press is None or self.key in self.board.na:
            return
        if (e.position().toPoint() - self._press).manhattanLength() < 6:
            return
        self._press = None
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(CHIP_MIME, self.key.encode())
        drag.setMimeData(mime)
        drag.setPixmap(self.grab())
        drag.setHotSpot(e.position().toPoint())
        self.setProperty("dragging", True)
        self.style().polish(self)
        drag.exec(Qt.DropAction.MoveAction)
        self.setProperty("dragging", False)
        self.style().polish(self)

    def mouseReleaseEvent(self, _e) -> None:  # noqa: N802
        self._press = None

    def mouseDoubleClickEvent(self, _e) -> None:  # noqa: N802
        if self.key not in self.board.na:
            self.board.toggle(self.key)


class ChipZone(QFrame):
    """Ablage (oben, gestrichelt) oder Reihe im Widget (unten)."""

    def __init__(self, board: ChipBoard, active: bool) -> None:
        super().__init__()
        self.board = board
        self.active = active
        self.setObjectName("chipact" if active else "chippool")
        self.setAcceptDrops(True)
        self.flow = FlowLayout(self)
        self.empty = QLabel(
            "Leer: Bausteine von oben hierher ziehen"
            if active
            else "ABLAGE (hierher ziehen = ausblenden)"
        )
        self.empty.setObjectName("chipempty")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def chips(self) -> list[Chip]:
        out = []
        for i in range(self.flow.count()):
            w = self.flow.itemAt(i).widget()
            if isinstance(w, Chip):
                out.append(w)
        return out

    def _over(self, on: bool) -> None:
        self.setProperty("over", on)
        self.style().polish(self)

    def dragEnterEvent(self, e) -> None:  # noqa: N802
        src = e.source()
        if e.mimeData().hasFormat(CHIP_MIME) and isinstance(src, Chip) and src.board is self.board:
            e.acceptProposedAction()
            self._over(True)

    def dragMoveEvent(self, e) -> None:  # noqa: N802
        e.acceptProposedAction()

    def dragLeaveEvent(self, _e) -> None:  # noqa: N802
        self._over(False)

    def dropEvent(self, e) -> None:  # noqa: N802
        self._over(False)
        key = bytes(e.mimeData().data(CHIP_MIME)).decode()
        e.acceptProposedAction()
        at = self.index_at(e.position().toPoint()) if self.active else None
        self.board.drop(key, self.active, at)  # Bausteine werden nur später gelöscht (deleteLater)

    def index_at(self, pos: QPoint) -> int:
        """Einfügestelle in der Reihe: vor dem Baustein, über dessen linker Hälfte man loslässt."""
        order = self.board.value_list()
        for c in self.chips():
            g = c.geometry()
            if pos.y() < g.top() - 2:
                return order.index(c.key)
            if g.top() - 2 <= pos.y() <= g.bottom() + 2 and pos.x() < g.center().x():
                return order.index(c.key)
        return len(order)


class ChipBoard(QWidget):
    """Bausteine wie im Entwurf: oben die Ablage (ausgeblendet), unten die Reihe im Widget.
    Ziehen = Reihenfolge ändern oder ein-/ausblenden, Doppelklick = ein/aus."""

    def __init__(self, opt: Opt, value: list[str], on_change) -> None:
        super().__init__()
        self.opt = opt
        self._on_change = on_change
        self._val: list[str] = []
        self._retired: list[QWidget] = []
        self.na: dict[str, str] = {}  # Baustein → warum es ihn im gewählten Spiel nicht gibt
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.pool = ChipZone(self, active=False)
        self.act = ChipZone(self, active=True)
        lay.addWidget(self.pool)
        lay.addWidget(_lab("Im Widget:", "chiplabel"))
        lay.addWidget(self.act)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.fill(value)

    def fill(self, value: list[str]) -> None:
        keys = [c[0] for c in self.opt.choices]
        self._val = [k for k in value if k in keys]
        self._draw()

    def value_list(self) -> list[str]:
        return list(self._val)

    def value(self) -> list[str]:
        return list(self._val)

    def _draw(self) -> None:
        names = {k: (n, t) for k, n, t in self.opt.choices}
        # Alte Bausteine erst beim nächsten Neuzeichnen löschen: der gerade gezogene Baustein
        # steckt beim Ablegen noch mitten im Ziehen (QDrag.exec) und darf dann noch nicht weg.
        for w in self._retired:
            w.deleteLater()
        self._retired = []
        for zone in (self.pool, self.act):
            while zone.flow.count():
                it = zone.flow.takeAt(0)
                w = it.widget()
                if w is not None and w is not zone.empty:
                    w.hide()
                    self._retired.append(w)
            zone.empty.hide()
        rest = [k for k, _, _ in self.opt.choices if k not in self._val or k in self.na]
        shown = [k for k in self._val if k not in self.na]
        for zone, keys in ((self.pool, rest), (self.act, shown)):
            if not keys:
                zone.flow.addWidget(zone.empty)
                zone.empty.show()
            for k in keys:
                c = Chip(self, k, *names[k])
                if k in self.na:
                    c.setProperty("na", True)
                    c.setToolTip(f"{names[k][0]} – {self.na[k]}")
                    c.setCursor(Qt.CursorShape.ForbiddenCursor)
                    f = c.font()
                    f.setStrikeOut(True)
                    c.setFont(f)
                zone.flow.addWidget(c)
                c.show()
            zone.updateGeometry()

    def set_unavailable(self, na: dict[str, str]) -> None:
        """Bausteine, die es im gewählten Spiel nicht gibt: durchgestrichen in der Ablage."""
        if na != self.na:
            self.na = dict(na)
            self._draw()

    def drop(self, key: str, active: bool, at: int | None) -> None:
        """Baustein ``key`` in die Reihe (an Stelle ``at``) oder in die Ablage legen."""
        if key not in [c[0] for c in self.opt.choices] or key in self.na:
            return
        new = list(self._val)
        old = new.index(key) if key in new else None
        if old is not None:
            new.pop(old)
        if active:
            if at is None:
                at = len(new)
            elif old is not None and old < at:
                at -= 1  # Stelle zählte den gezogenen Baustein noch mit
            new.insert(max(0, min(at, len(new))), key)
        self._set(new)

    def toggle(self, key: str) -> None:
        if key in self._val:
            self._set([k for k in self._val if k != key])
        else:
            self._set([*self._val, key])

    def _set(self, new: list[str]) -> None:
        if new == self._val:
            return
        self._val = new
        self._draw()
        self._on_change(self.value())


class ColorButton(QWidget):
    """Farbfeld zum Anklicken; ↺ setzt auf die Farbe des Styles bzw. den Standard zurück."""

    def __init__(self, opt: Opt, value: str | None, on_change, parent: QWidget) -> None:
        super().__init__()
        self.opt = opt
        self._on_change = on_change
        self._parent = parent
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.btn = QPushButton()
        self.btn.setObjectName("swatch")
        self.btn.clicked.connect(self._pick)
        lay.addWidget(self.btn)
        self.reset = QPushButton("↺")
        self.reset.setObjectName("tiny")
        self.reset.setToolTip(
            "Zurück auf Standard" if opt.default else "Zurück auf die Farbe des Styles"
        )
        self.reset.clicked.connect(lambda: self.set(opt.default, emit=True))
        lay.addWidget(self.reset)
        self.info = QLabel()
        self.info.setObjectName("hint")
        lay.addWidget(self.info)
        lay.addStretch(1)
        self.set(value)

    def set(self, value: str | None, emit: bool = False) -> None:
        self.value = value
        if value:
            self.btn.setStyleSheet(f"background:{value}; border:1px solid #6b717b;")
            self.info.setText("")
        else:
            self.btn.setStyleSheet(
                "background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #3a3f48,stop:0.5 #3a3f48,"
                "stop:0.51 #23262c,stop:1 #23262c); border:1px dashed #6b717b;"
            )
            self.info.setText("wie Style")
        if emit:
            self._on_change(value)

    def _pick(self) -> None:
        start = QColor(self.value) if self.value else QColor("#ffffff")
        c = QColorDialog.getColor(start, self._parent, self.opt.label)
        if c.isValid():
            self.set(c.name(), emit=True)


def _check_svg() -> str:
    """Häkchen für die Kästchen (Qt-Stylesheets brauchen dafür eine Bilddatei)."""
    path = Path(tempfile.gettempdir()) / "boxenfunk-haken.svg"
    try:
        if not path.exists():
            path.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M3.5 8.4l3 '
                '3 6-6.6" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round" '
                'stroke-linejoin="round"/></svg>',
                encoding="utf-8",
            )
    except OSError:
        return ""
    return path.as_posix()


# Aussehen wie im Entwurf (design/*-einstellungen.html): Kopf mit Spiel und Situation, Reiter als
# Knopfleiste in der Mitte, Einstellungen in einem Kasten, Vorschau darunter.
FRAME_STYLE = """
QDialog { background:#1e2024; }
QFrame#dhead, QFrame#dctx, QFrame#dtabs { background:#1e2024; border:0;
  border-bottom:1px solid #34383f; }
QFrame#dhead QWidget, QFrame#dctx QWidget, QFrame#dtabs QWidget { background:transparent; }
QFrame#dhead QPushButton#segb, QFrame#dctx QPushButton#segb, QFrame#dtabs QPushButton#segb {
  background:#2c3038; }
QFrame#dhead QPushButton#segb:checked, QFrame#dctx QPushButton#segb:checked,
QFrame#dtabs QPushButton#segb:checked { background:#4a6fb3; }
QLabel#dtitle { font-size:16px; font-weight:700; color:#e9ecf1; }
QLabel#dlab { color:#9aa3b0; font-weight:600; font-size:13px; }
QPushButton#segb { background:#2c3038; color:#e9ecf1; border:1px solid #3a3f48; border-radius:0;
  padding:5px 11px; font-weight:600; font-size:13px; margin:0; }
QPushButton#segb[pos="first"] { border-top-left-radius:4px; border-bottom-left-radius:4px; }
QPushButton#segb[pos="last"] { border-top-right-radius:4px; border-bottom-right-radius:4px; }
QPushButton#segb[pos="only"] { border-radius:4px; }
QPushButton#segb:checked { background:#4a6fb3; border-color:#4a6fb3; color:#ffffff; }
QPushButton#segb:hover { border-color:#6f9fd6; }
QPushButton#segb:disabled { color:#6b717b; }
QGroupBox#grp { border:1px solid #3a3f48; border-radius:7px; margin-top:12px;
  padding:22px 14px 12px 14px; }
QGroupBox#grp::title { subcontrol-origin:margin; subcontrol-position:top left; left:16px;
  padding:2px 8px; background:#2c3038; color:#e9ecf1; border-radius:3px; font-weight:700; }
QLabel#olab { color:#e9ecf1; font-weight:600; font-size:14px; }
QLabel#olab[na="true"] { color:#6b717b; }
QLabel#pill { background:#2c3038; color:#e9ecf1; font-weight:700; border-radius:3px;
  padding:2px 8px; }
QLabel#offmsg { background:#111418; color:#ffffff; border-radius:6px; padding:14px 18px;
  font-weight:600; }
QLabel#note { color:#c9ced6; font-size:12px; background:transparent; }
QCheckBox::indicator { width:18px; height:18px; border:1.5px solid #8a929e; border-radius:3px;
  background:#121417; }
QCheckBox::indicator:checked { background:#4a6fb3; border-color:#4a6fb3; image:url(HAKEN); }
QCheckBox::indicator:disabled { border-color:#4a4f58; }
QCheckBox::indicator:checked:disabled { background:#5b616b; border-color:#5b616b; }
QScrollArea#body { border:0; background:transparent; }
QWidget#bodyw { background:transparent; }
"""


class Seg(QWidget):
    """Knopfleiste (wie „XS S M L“ oder „LMU | iRacing“ im Entwurf): genau ein Knopf aktiv."""

    def __init__(self, choices, value=None, on_change=None) -> None:
        super().__init__()
        self._on_change = on_change
        self.buttons: dict = {}
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        n = len(choices)
        for i, (v, label) in enumerate(choices):
            b = QPushButton(label)
            b.setObjectName("segb")
            b.setCheckable(True)
            b.setProperty(
                "pos", "only" if n == 1 else "first" if i == 0 else "last" if i == n - 1 else "mid"
            )
            b.clicked.connect(lambda _on=False, vv=v: self._click(vv))
            lay.addWidget(b)
            self.buttons[v] = b
        lay.addStretch(1)
        self.value = None
        self.set(value)

    def set(self, value) -> None:
        self.value = value
        for v, b in self.buttons.items():
            b.setChecked(v == value)

    def _click(self, v) -> None:
        self.set(v)
        if self._on_change is not None:
            self._on_change(v)

    def set_available(self, v, ok: bool, why: str = "") -> None:
        b = self.buttons.get(v)
        if b is None:
            return
        f = b.font()
        f.setStrikeOut(not ok)
        b.setFont(f)
        b.setEnabled(ok)
        b.setToolTip("" if ok else why)


class CurrentStack(QStackedWidget):
    """Stapel, der nur so hoch ist wie der gerade sichtbare Reiter."""

    def sizeHint(self) -> QSize:  # noqa: N802
        w = self.currentWidget()
        return w.sizeHint() if w is not None else super().sizeHint()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        w = self.currentWidget()
        return w.minimumSizeHint() if w is not None else super().minimumSizeHint()


class HatchPane(QWidget):
    """Vorschau-Fläche wie im Entwurf: blau mit weißem Rautengitter (= durchsichtig, dort sieht
    man später das Spiel). Das Widget steht oben links in echter Größe."""

    def __init__(self) -> None:
        super().__init__()
        self.pm: QPixmap | None = None
        self.message = ""
        self.setMinimumHeight(300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_pixmap(self, pm: QPixmap | None) -> None:
        self.pm = pm
        h = 300 if pm is None else max(300, pm.height() + 48)
        if self.height() != h:
            self.setFixedHeight(min(h, 640))
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 5, 5)
        p.setClipPath(path)
        p.fillRect(self.rect(), QColor("#3d73bb"))
        pen = QPen(QColor(255, 255, 255, 120), 1.6)
        p.setPen(pen)
        step = 44
        w, h = self.width(), self.height()
        for x in range(-h, w + h, step):
            p.drawLine(x, 0, x + h, h)
            p.drawLine(x, h, x + h, 0)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self.message:
            f = p.font()
            f.setBold(True)
            f.setPixelSize(14)
            p.setFont(f)
            r = QRectF(0, 0, min(460, w - 40), 0)
            br = p.boundingRect(r, Qt.TextFlag.TextWordWrap, self.message)
            box = QRectF(
                (w - br.width()) / 2 - 18,
                (h - br.height()) / 2 - 14,
                br.width() + 36,
                br.height() + 28,
            )
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(17, 20, 24, 235))
            p.drawRoundedRect(box, 6, 6)
            p.setPen(QColor("#ffffff"))
            p.drawText(
                box.adjusted(18, 14, -18, -14),
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                self.message,
            )
        elif self.pm is not None and not self.pm.isNull():
            pw, ph = self.pm.width(), self.pm.height()
            k = min(1.0, (w - 48) / pw, (h - 48) / ph)
            p.drawPixmap(QRectF(24, 24, pw * k, ph * k), self.pm, QRectF(0, 0, pw, ph))
        p.end()


def _lab(text: str, name: str = "") -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    return lb


def _hint(text: str) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName("hint")
    lb.setWordWrap(True)
    return lb


def _is_seg(opt: Opt) -> bool:
    """Wenige kurze Auswahlwerte als Knopfleiste (wie im Entwurf), sonst Aufklappliste."""
    if opt.kind != "choice" or opt.key == "schrift":
        return False
    return len(opt.choices) <= 5 and sum(len(c[1]) for c in opt.choices) <= 46


def _control(o: Overlay, opt: Opt, val, setv, dialog: QWidget) -> QWidget:
    """Bedienelement für eine Einstellung; ``setv`` speichert den neuen Wert."""
    if opt.kind == "bool":
        w = QCheckBox()
        w.setChecked(bool(val))
        w.toggled.connect(lambda on: setv(bool(on)))
    elif opt.kind == "choice" and _is_seg(opt):
        w = Seg(opt.choices, val, setv)
    elif opt.kind == "choice":
        w = QComboBox()
        for v, label in opt.choices:
            w.addItem(label, v)
        w.setCurrentIndex(max(0, w.findData(val)))
        w.setMaximumWidth(250)
        w.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        w.setMinimumContentsLength(12)
        w.currentIndexChanged.connect(lambda _i, ww=w: setv(ww.currentData()))
    elif opt.kind == "int":
        w = QSpinBox()
        w.setRange(int(opt.lo), int(opt.hi))
        w.setSingleStep(int(opt.step) or 1)
        w.setSuffix(opt.suffix)
        w.setValue(int(val))
        w.setMinimumWidth(90)
        w.valueChanged.connect(lambda v: setv(int(v)))
    elif opt.kind == "float":
        w = QDoubleSpinBox()
        w.setRange(float(opt.lo), float(opt.hi))
        w.setSingleStep(float(opt.step))
        w.setDecimals(1 if opt.step >= 0.1 else 2)
        w.setSuffix(opt.suffix)
        w.setValue(float(val))
        w.setMinimumWidth(90)
        w.valueChanged.connect(lambda v: setv(round(float(v), 2)))
    elif opt.kind == "slider":
        w = QWidget()
        hl = QHBoxLayout(w)
        hl.setContentsMargins(0, 0, 0, 0)
        sl = QSlider(Qt.Orientation.Horizontal)
        sl.setRange(int(opt.lo), int(opt.hi))
        sl.setValue(int(val))
        sl.setMinimumWidth(120)
        num = _lab(f"{int(val)}{opt.suffix}")
        num.setMinimumWidth(46)
        sl.valueChanged.connect(lambda v, n=num: (n.setText(f"{v}{opt.suffix}"), setv(int(v))))
        hl.addWidget(sl, 1)
        hl.addWidget(num)
        w.slider = sl  # für Tests und Zurücksetzen
        w.num = num
    elif opt.kind == "color":
        w = ColorButton(opt, val, setv, dialog)
    elif opt.kind == "order":
        w = ChipBoard(opt, list(val or ()), setv)
    else:  # unbekannte Art: nur anzeigen
        w = _lab(str(val))
    if opt.hint:
        w.setToolTip(opt.hint)
    return w


def _set_control(w: QWidget, opt: Opt, val) -> None:
    """Bedienelement auf einen Wert stellen, ohne erneut zu speichern."""
    w.blockSignals(True)
    try:
        if isinstance(w, QCheckBox):
            w.setChecked(bool(val))
        elif isinstance(w, Seg):
            w.set(val)
        elif isinstance(w, QComboBox):
            w.setCurrentIndex(max(0, w.findData(val)))
        elif isinstance(w, QSpinBox | QDoubleSpinBox):
            w.setValue(val)
        elif isinstance(w, ColorButton):
            w.set(val)
        elif isinstance(w, ChipBoard):
            w.fill(list(val or ()))
        elif hasattr(w, "slider"):
            w.slider.blockSignals(True)
            w.slider.setValue(int(val))
            w.slider.blockSignals(False)
            w.num.setText(f"{int(val)}{opt.suffix}")
    finally:
        w.blockSignals(False)


# Größe wie im Entwurf (XS S M L); auf dem Bildschirm geht es weiter stufenlos an der Ecke.
SIZE_STEPS = (("XS", 0.8), ("S", 0.9), ("M", 1.0), ("L", 1.2))
SIZE_OPT = Opt("_groesse", "Größe", "choice", "M", choices=tuple((k, k) for k, _ in SIZE_STEPS))
WIDTH_OPT = Opt(
    "_breite",
    "Breite",
    "slider",
    100,
    lo=60,
    hi=200,
    suffix=" %",
    hint="Breiter oder schmaler (auf dem Bildschirm: an der linken oder rechten Kante ziehen).",
)


def _size_key(scale: float) -> str | None:
    for k, v in SIZE_STEPS:
        if abs(scale - v) < 0.04:
            return k
    return None


# Hinweise unter der Vorschau, nach den Entwürfen (ohne „Muster, kein fertiges Programm“)
NOTES = {
    "standings": "Alle Werte in der Vorschau sind Beispieldaten. Die blaue Fläche steht für "
    "„durchsichtig“: dort sieht man später das Spiel. Position und Größe stellst du auch direkt "
    "auf dem Bildschirm mit der Maus ein („Overlay verschieben“).",
    "relative": "Oben: Autos, die auf der Strecke vor dir sind, unten: hinter dir, rechts der "
    "Abstand in Sekunden. Box-Anzeige „PIT“ leuchtet je nach Zustand (Farben unter „Sonstiges“); "
    "PEN = offene Strafe.",
    "delta": "Grün = du bist gerade schneller als die Vergleichsrunde, rot = langsamer. Der Pfeil "
    "zeigt, ob du in diesem Moment Zeit gewinnst oder verlierst. Unten die geschätzte Rundenzeit "
    "(abwählbar unter „Inhalt“).",
    "inputs": "Die Bremslinie wird gelb, wenn ABS eingreift. „TC markieren“ gibt es nur in LMU. "
    "LEDs: links = linke Räder, rechts = rechte Räder, oben = vorne, unten = hinten. Rot = Rad "
    "blockiert, lila = Rad dreht durch. ABS lässt alle LEDs gelb flackern, TC blau. iRacing meldet "
    "nur ABS, darum sind dort TC, Blockieren und Durchdrehen durchgestrichen. Schaltblitze: "
    "LED-Reihe oben, grün → gelb → rot mit der Drehzahl, blinkt am Schaltpunkt.",
    "energie": "Die Zahl rechts sind die Runden, die du mit dem Rest noch fahren kannst. In LMU "
    "wird der knappere Wert (VE oder Sprit) markiert. +1 Runde: so viel darfst du pro Runde "
    "verbrauchen, um eine Runde länger zu fahren. iRacing kennt keine VE, dort wird nur mit Sprit "
    "gerechnet. Nachtanken bis zum Ende: so viel müsstest du jetzt tanken, einmal genau und "
    "einmal mit Sicherheitsrunden.",
    "spritrechner": "Ø = Schnitt der letzten sauberen Runden, QUALI = schnellste Runde, LAST = "
    "letzte Runde. BOX = so viel musst du beim Stopp tanken.",
    "flaggen": "Die Flaggen stehen als Stapel untereinander und erscheinen nur, wenn sie gerade "
    "gelten. Auf dem Bildschirm verschiebst du den ganzen Stapel. Gelb zeigt den Abstand zur "
    "Gefahr: ▲ = vor dir, ▼ = schon hinter dir. „Box angefordert“ gibt es nur in LMU.",
    "cod": "Der Kreis ist eine Runde der Strecke, der Strich oben ist Start/Ziel. Weißer Punkt = "
    "du jetzt, gestrichelter Kreis = wo du nach einem Stopp genau jetzt wieder rauskommst. Der "
    "rote Bogen ist die Zeit, die der Stopp kostet, der gelbe Bereich die Unsicherheit. Die Liste "
    "zeigt die Autos direkt davor und dahinter mit Abstand in Sekunden; schnellere Klassen sind "
    "rot geschrieben. Der Boxenverlust wird mit jedem Stopp dazugelernt (je Strecke), bis dahin "
    "steht „Startwert“ unten; du kannst auch einen eigenen Wert eintragen. Mit „Aus Boxenmenü "
    "übernehmen“ holt die App Reifen- und Fahrerwechsel selbst aus deinen Boxeinstellungen "
    "(grünes „auto“), wenn das Spiel sie verrät; iRacing verrät den Fahrerwechsel nicht, den "
    "stellst du dort selbst ein.",
    "strategie": "Hier geht es um den Plan: wann rein, was passiert beim Stopp, wo komme ich raus. "
    "In der Zeitleiste sind gefahrene Stints dunkler, geplante gestreift, der weiße Strich ist "
    "„jetzt“ und der grüne Rahmen das Boxenfenster. Das Fenster endet mit der letzten Runde, die "
    "VE und Sprit noch sicher schaffen, und beginnt so früh, dass kein zusätzlicher Stopp nötig "
    "wird. Fahrerwechsel erkennt die App selbst am Namen des Fahrers im Auto; wer am wenigsten "
    "gefahren ist, wird als Nächster eingeplant. Der Platz nach dem Stopp geht von den Abständen "
    "aus, wie sie gerade sind. In LMU rechnet das Widget auch weiter, wenn ein Teamkollege fährt.",
    "reifen": "Nur für LMU (iRacing liefert Reifentemperaturen nur in der Box). Kompakt: vier "
    "farbige Reifen mit Temperatur und Abnutzung, darunter auf Wunsch Wasser und Öl. Normal: "
    "ausführlich mit Ring (Rest-Gummi), Temperatur, Druck und Bremse.",
}
SIT_NOTE = (
    "<b>Spielsituation:</b> Für jedes Spiel und jede Situation (Training, Quali, Rennen, "
    "Wiederholung, Garage, Zuschauen beim Teamauto) gibt es eigene Einstellungen, und du kannst "
    "das Widget dort ganz ausblenden. „Für alle Situationen“ übernimmt die Einstellungen dieses "
    "Widgets in alle Situationen des gewählten Spiels."
)
LEGENDS = {
    "relative": (
        ("#e8b84a", "ich"),
        ("#ff7b72", "Auto liegt Runde(n) vor mir (nicht verteidigen)"),
        ("#6ea8ff", "Auto liegt Runde(n) hinter mir (überrundet)"),
        ("#ffffff", "gleiche Runde (echter Kampf)"),
    )
}
TAB_NOTES = {
    ("relative", "Allgemein"): "Fahrerzeile fest: Platz · Startnummer · Name · Marke · Abstand. "
    "Hier wird bewusst weniger eingestellt als bei den Standings.",
    ("standings", "Fahrerzeile"): "Spaltenbreiten: „Overlay verschieben“, dann auf den Bleistift "
    "oben rechts am Standings klicken und die gestrichelten Linien ziehen.",
}
PREVIEW_MODES = {"standings", "relative"}  # Vorschau mit Quali | Rennen | Animation


class SettingsDialog(QDialog):
    """Einstellfenster eines Widgets, genau nach den Entwürfen."""

    def __init__(self, ctl: Controller, o: Overlay, parent: QWidget, anim_tab=None) -> None:
        from boxenfunk.overlay.controller import GAMES, PRESETS

        super().__init__(parent)
        self.ctl = ctl
        self.o = o
        self.game = ctl.game
        self.sit = ctl.preset
        self.mode = "rennen"
        self.setWindowTitle(f"{o.title} — Einstellungen")
        self.setStyleSheet(
            parent.styleSheet() + DIALOG_STYLE + FRAME_STYLE.replace("HAKEN", _check_svg())
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Kopf: Spiel links, Titel in der Mitte
        head = QFrame()
        head.setObjectName("dhead")
        hl = QGridLayout(head)
        hl.setContentsMargins(12, 8, 12, 8)
        left = QHBoxLayout()
        left.setSpacing(8)
        left.addWidget(_lab("Voreinstellung für", "dlab"))
        self.game_seg = Seg(GAMES, self.game, self._set_game)
        left.addWidget(self.game_seg)
        hl.addLayout(left, 0, 0, Qt.AlignmentFlag.AlignLeft)
        hl.addWidget(
            _lab(f"{o.title} — Einstellungen", "dtitle"), 0, 1, Qt.AlignmentFlag.AlignCenter
        )
        hl.addWidget(QWidget(), 0, 2)
        hl.setColumnStretch(0, 1)
        hl.setColumnStretch(2, 1)
        outer.addWidget(head)

        # Spielsituation + „In dieser Situation zeigen“
        ctx = QFrame()
        ctx.setObjectName("dctx")
        cl = QHBoxLayout(ctx)
        cl.setContentsMargins(12, 6, 12, 6)
        cl.setSpacing(16)
        cl.addStretch(1)
        cl.addWidget(_lab("Spielsituation", "dlab"))
        self.sit_seg = Seg(PRESETS, self.sit, self._set_sit)
        cl.addWidget(self.sit_seg)
        self.show_cb = QCheckBox("In dieser Situation zeigen")
        self.show_cb.toggled.connect(self._set_shown)
        cl.addWidget(self.show_cb)
        cl.addStretch(1)
        outer.addWidget(ctx)

        # Reiter als Knopfleiste in der Mitte, rechts Zurücksetzen / Übernehmen
        bar = QFrame()
        bar.setObjectName("dtabs")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(12, 6, 12, 6)
        by_tab: dict[str, list[Opt]] = {}
        for opt in o.OPTIONS:
            by_tab.setdefault(opt.tab, []).append(opt)
        names = list(by_tab)
        if anim_tab is not None:
            # Animation wie im Entwurf nach den Zeilen-Reitern, vor Hintergrund/Sonstiges
            at = next((i for i, n in enumerate(names) if n in ("Hintergrund", "Sonstiges")), None)
            names.insert(len(names) if at is None else at, "Animation")
        self.tab_seg = Seg([(n, n.replace("&", "&&")) for n in names], names[0], self._set_tab)
        self.tab_seg.layout().takeAt(self.tab_seg.layout().count() - 1)  # keine Dehnung
        bl.addStretch(1)
        bl.addWidget(self.tab_seg)
        bl.addStretch(1)
        self.copy_btn = QPushButton("Für alle Situationen")
        self.copy_btn.setObjectName("sm")
        self.copy_btn.setToolTip(
            "Die Einstellungen dieses Widgets in alle Situationen des gewählten Spiels übernehmen"
        )
        self.copy_btn.clicked.connect(self._copy_all)
        bl.addWidget(self.copy_btn)
        reset = QPushButton("↺")
        reset.setObjectName("sm")
        reset.setToolTip("Alle Einstellungen dieses Widgets (in dieser Situation) auf Standard")
        reset.clicked.connect(lambda: ctl.reset_widget_opts(o.key, self.game, self.sit))
        bl.addWidget(reset)
        outer.addWidget(bar)

        # Inhalt (scrollbar): Einstellungen, Vorschau, Hinweise
        body = QScrollArea()
        body.setObjectName("body")
        body.setWidgetResizable(True)
        body.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName("bodyw")
        il = QVBoxLayout(inner)
        il.setContentsMargins(18, 10, 18, 14)
        il.setSpacing(10)
        body.setWidget(inner)
        outer.addWidget(body, 1)

        self.controls: dict[str, QWidget] = {}
        self.labels: dict[str, QLabel] = {}
        self.auto_badges: dict[str, QLabel] = {}
        self.pages = CurrentStack()
        self.page_of: dict[str, int] = {}
        for i, name in enumerate(names):
            if name == "Animation":
                page = self._group("Animation", [anim_tab])
            else:
                page = self._tab_page(name, by_tab[name], first=(i == 0))
            self.page_of[name] = self.pages.addWidget(page)
        self.pages.currentChanged.connect(lambda _i: self._fit_pages())
        il.addWidget(self.pages)

        # Vorschau
        ph = QHBoxLayout()
        ph.setSpacing(8)
        ph.addWidget(_lab("Vorschau", "pill"))
        self.mode_seg = None
        if o.key in PREVIEW_MODES:
            self.mode_seg = Seg(
                (("quali", "Quali"), ("rennen", "Rennen"), ("animation", "Animation")),
                self.mode,
                self._set_mode,
            )
            ph.addWidget(self.mode_seg)
        ph.addStretch(1)
        il.addLayout(ph)
        self.preview = type(o)(1.0, o.logos) if hasattr(o, "logos") else type(o)(1.0)
        self.preview.show_samples = True  # Flaggen: Beispiel-Kacheln, auch wenn gerade keine gilt
        self.sim_buttons: dict = {}
        if o.key == "flaggen":
            il.addLayout(self._sim_row())
        if hasattr(o, "col_widths"):
            self.preview.col_widths = o.col_widths  # gleiche Spaltenbreiten wie auf dem Bildschirm
        self.pane = HatchPane()
        self.prev_stack = QStackedWidget()
        self.prev_stack.addWidget(self.pane)
        self.anim_prev = None
        if o.key in PREVIEW_MODES:
            from boxenfunk.overlay.anim_preview import AnimPreview

            wrap = QWidget()
            wl = QVBoxLayout(wrap)
            wl.setContentsMargins(0, 0, 0, 0)
            self.anim_prev = AnimPreview(o.key)
            self.anim_prev.setMaximumWidth(560)
            wl.addWidget(self.anim_prev)
            wl.addWidget(
                _hint("So tauschen die Zeilen beim Überholen die Plätze (Reiter „Animation“).")
            )
            wl.addStretch(1)
            self.prev_stack.addWidget(wrap)
        il.addWidget(self.prev_stack)
        if o.key in LEGENDS:
            lg = QHBoxLayout()
            lg.setSpacing(16)
            for color, text in LEGENDS[o.key]:
                lb = _lab(f'<span style="color:{color}">■</span> {text}', "note")
                lg.addWidget(lb)
            lg.addStretch(1)
            il.addLayout(lg)
        note = _lab(f"{NOTES.get(o.key, '')} {SIT_NOTE}", "note")
        note.setWordWrap(True)
        note.setTextFormat(Qt.TextFormat.RichText)
        il.addWidget(note)
        il.addStretch(1)
        self.resize(1240, 900)

        # Vorschau laufen lassen, solange das Fenster offen ist
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.step)
        self.refresh_controls()

    # -- Aufbau --

    def _group(self, title: str, widgets: list[QWidget]) -> QWidget:
        g = QGroupBox(title)
        g.setObjectName("grp")
        gl = QVBoxLayout(g)
        gl.setSpacing(8)
        for w in widgets:
            gl.addWidget(w)
        return g

    def _tab_page(self, name: str, opts: list[Opt], first: bool) -> QWidget:
        """Ein Reiter: Einstellungen in Spalten nebeneinander, Bausteine darunter."""
        pairs: list = []  # (Überschrift | (Opt, Beschriftung, Bedienelement))
        orders: list[Opt] = []
        notes: list[str] = []
        group = None
        extra = [SIZE_OPT] + ([WIDTH_OPT] if self.o.can_stretch_w else []) if first else []
        at = getattr(self.o, "size_at", None)  # Größe/Breite an der Stelle wie im Entwurf
        seq = [*opts[:at], *extra, *opts[at:]] if at is not None else [*opts, *extra]
        for opt in seq:
            if opt.kind == "order":
                orders.append(opt)
                continue
            if opt.group and opt.group != group:
                group = opt.group
                pairs.append(group)
            w = self._make(opt)
            lb = _lab(opt.label, "olab")
            if opt.hint:
                lb.setToolTip(opt.hint)
            self.labels[opt.key] = lb
            if (self.o.key, opt.key) in AUTO_BY:
                # Grünes „auto“ hinter der Beschriftung (wie im Entwurf)
                badge = _lab("auto", "auto")
                badge.setToolTip("kommt automatisch aus dem Boxenmenü")
                badge.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
                self.auto_badges[opt.key] = badge
                box = QWidget()
                bxl = QHBoxLayout(box)
                bxl.setContentsMargins(0, 0, 0, 0)
                bxl.setSpacing(5)
                bxl.addWidget(lb)
                bxl.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
                bxl.addStretch(1)
                pairs.append((opt, box, w))
            else:
                pairs.append((opt, lb, w))
            if opt.note:
                notes.append(opt.note)
        widgets: list[QWidget] = []
        if pairs:
            n = len(pairs)
            rows = max(3, math.ceil(n / 4))
            ncol = max(1, min(4, math.ceil(n / rows)))
            if any(isinstance(p, tuple) and p[0].kind == "color" for p in pairs):
                ncol = max(1, min(3, ncol))
            items = [_lab(p, "sub") if isinstance(p, str) else p for p in pairs]
            while True:
                grid = self._place(items, ncol, getattr(self.o, "TAB_COLS", {}).get(name))
                # Zu breit fürs Fenster (lange Texte, größere Schrift unter Windows)? Dann eine
                # Spalte weniger. Gemessen wird, bevor die Anordnung an ein Fenster kommt.
                if ncol == 1 or grid.sizeHint().width() <= 1150:
                    break
                while grid.count():
                    grid.takeAt(0)
                grid.deleteLater()
                ncol -= 1
            gw = QWidget()
            gw.setLayout(grid)
            widgets.append(gw)
        for opt in orders:
            w = self._make(opt)
            lb = _lab(f"<b>{opt.label}</b>", "olab")
            self.labels[opt.key] = lb
            widgets.append(lb)
            widgets.append(w)
            if opt.note:
                widgets.append(_hint(opt.note))
        for n in notes:
            widgets.append(_hint(n))
        if (self.o.key, name) in TAB_NOTES:
            widgets.append(_hint(TAB_NOTES[(self.o.key, name)]))
            if self.o.key == "standings":
                b = QPushButton("Spaltenbreiten zurücksetzen")
                b.setObjectName("sm")
                b.clicked.connect(self.ctl._reset_columns)
                hb = QWidget()
                hbl = QHBoxLayout(hb)
                hbl.setContentsMargins(0, 0, 0, 0)
                hbl.addWidget(b)
                hbl.addStretch(1)
                widgets.append(hb)
        return self._group(name, widgets)

    @staticmethod
    def _place(items: list, ncol: int, cols: tuple[int, ...] | None = None) -> QGridLayout:
        """Beschriftung + Bedienelement spaltenweise von oben nach unten anordnen.

        ``cols``: feste Anzahl je Spalte (wie im Entwurf), sonst gleichmäßig verteilt."""
        rows = math.ceil(len(items) / ncol)
        spots = []
        if cols and sum(cols) == len(items):
            ncol = len(cols)
            spots = [(c, r) for c, n in enumerate(cols) for r in range(n)]
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        for i, p in enumerate(items):
            col, row = spots[i] if spots else divmod(i, rows)
            c = col * 3
            if isinstance(p, QLabel):
                grid.addWidget(p, row, c, 1, 2)
                continue
            _opt, lb, w = p
            grid.addWidget(lb, row, c)
            grid.addWidget(w, row, c + 1, Qt.AlignmentFlag.AlignLeft)
            if col < ncol - 1:
                grid.setColumnMinimumWidth(c + 2, 26)
        grid.setColumnStretch(ncol * 3, 1)
        return grid

    def _make(self, opt: Opt) -> QWidget:
        if opt is SIZE_OPT:
            w = Seg(opt.choices, None, self._set_size)
        elif opt is WIDTH_OPT:
            w = _control(self.o, opt, 100, self._set_width, self)
        else:
            val = self.ctl.widget_opts(self.o.key, self.game, self.sit).get(opt.key)
            w = _control(self.o, opt, val, lambda v, k=opt.key: self._setv(k, v), self)
        self.controls[opt.key] = w
        return w

    # -- Werte --

    def _setv(self, name: str, value) -> None:
        self.ctl.set_widget_opt(self.o.key, name, value, self.game, self.sit)
        if self.auto_badges:
            self._refresh_auto()
        self._preview_opts()

    def _set_size(self, k: str) -> None:
        self.ctl.set_widget_size(
            self.o.key, scale=dict(SIZE_STEPS)[k], game=self.game, sit=self.sit
        )
        self._preview_opts()

    def _set_width(self, pct: int) -> None:
        self.ctl.set_widget_size(self.o.key, width=pct / 100, game=self.game, sit=self.sit)
        self._preview_opts()

    def _set_game(self, g: str) -> None:
        self.game = g
        self.refresh_controls()

    def _set_sit(self, s: str) -> None:
        self.sit = s
        self.refresh_controls()

    def _set_tab(self, name: str) -> None:
        self.pages.setCurrentIndex(self.page_of[name])

    def _set_mode(self, m: str) -> None:
        self.mode = m
        self.prev_stack.setCurrentIndex(1 if m == "animation" and self.anim_prev else 0)
        if self.anim_prev is not None and m == "animation":
            a = self.ctl._anim_cfg(self.o.key)
            self.anim_prev.configure(a["art"], a["tempo"])
        self.step(advance=False)

    def _set_shown(self, on: bool) -> None:
        self.ctl.set_shown(self.o.key, on, self.game, self.sit)
        self.step(advance=False)

    def _copy_all(self) -> None:
        self.ctl.copy_widget_opts(self.o.key, self.game, self.sit)

    def _fit_pages(self) -> None:
        """Der Stapel nimmt nur die Höhe des sichtbaren Reiters ein."""
        self.pages.updateGeometry()

    def refresh_shown(self) -> None:
        self.show_cb.blockSignals(True)
        self.show_cb.setChecked(self.ctl.is_shown(self.o.key, self.game, self.sit))
        self.show_cb.blockSignals(False)

    def refresh_controls(self) -> None:
        """Alle Bedienelemente auf Spiel + Situation stellen (auch nach „Zurücksetzen“)."""
        vals = self.ctl.widget_opts(self.o.key, self.game, self.sit)
        by_key = {x.key: x for x in self.o.OPTIONS}
        for k, w in self.controls.items():
            if k in by_key:
                _set_control(w, by_key[k], vals.get(k))
        scale, width = self.ctl.widget_size(self.o.key, self.game, self.sit)
        if SIZE_OPT.key in self.controls:
            self.controls[SIZE_OPT.key].set(_size_key(scale))
        if WIDTH_OPT.key in self.controls:
            _set_control(self.controls[WIDTH_OPT.key], WIDTH_OPT, round(width * 100))
        self.game_seg.set(self.game)
        self.sit_seg.set(self.sit)
        self.refresh_shown()
        self._refresh_available()
        self._fit_pages()
        self._preview_opts()

    def _refresh_available(self) -> None:
        """Was es im gewählten Spiel nicht gibt, durchstreichen (wie im Entwurf)."""
        from boxenfunk.overlay.options import GAME_NAMES, available, only_in

        for opt in self.o.OPTIONS:
            w = self.controls.get(opt.key)
            if w is None:
                continue
            ok = available(self.o.key, opt.key, self.game)
            lb = self.labels.get(opt.key)
            if lb is not None:
                f = lb.font()
                f.setStrikeOut(not ok)
                lb.setFont(f)
                lb.setProperty("na", not ok)
                lb.style().unpolish(lb)
                lb.style().polish(lb)
                lb.setToolTip(
                    opt.hint if ok else f"Gibt es nur in {GAME_NAMES[only_in(self.o.key, opt.key)]}"
                )
            w.setEnabled(ok)
            if isinstance(w, ChipBoard):
                w.set_unavailable(
                    {
                        c[0]: f"gibt es nur in {GAME_NAMES[g]}"
                        for c in opt.choices
                        if (g := only_in(self.o.key, opt.key, c[0])) and g != self.game
                    }
                )
            elif isinstance(w, Seg):
                for c in opt.choices:
                    g = only_in(self.o.key, opt.key, c[0])
                    w.set_available(
                        c[0],
                        not g or g == self.game,
                        f"Gibt es nur in {GAME_NAMES.get(g or '', '')}",
                    )
        self._refresh_auto()
        for k, b in self.sim_buttons.items():
            g = only_in(self.o.key, "flaggen", k)
            ok = not g or g == self.game
            f = b.font()
            f.setStrikeOut(not ok)
            b.setFont(f)
            b.setEnabled(ok)
            if not ok and b.isChecked():
                self._sim_toggle(k, False)

    def _refresh_auto(self) -> None:
        """Grünes „auto“: der Wert kommt aus dem Boxenmenü des Spiels, das Häkchen ist dann gesperrt
        (wie im Entwurf). Wo das Spiel es nicht verrät, bleibt es zum Selbsteinstellen."""
        vals = self.ctl.widget_opts(self.o.key, self.game, self.sit)
        for key, badge in self.auto_badges.items():
            switch, games, why = AUTO_BY[(self.o.key, key)]
            on = bool(vals.get(switch))
            auto = on and self.game in games
            badge.setVisible(auto)
            w = self.controls.get(key)
            if w is not None:
                w.setEnabled(not auto)
                opt = next((o for o in self.o.OPTIONS if o.key == key), None)
                w.setToolTip(
                    "kommt automatisch aus dem Boxenmenü"
                    if auto
                    else (why if on and why else (opt.hint if opt else ""))
                )

    # -- Vorschau --

    def _sim_row(self) -> QHBoxLayout:
        """Flaggen zum Ausprobieren an- und ausschalten, „▶ Ablauf“ spielt eine Runde durch
        (wie „Simulation“ im Entwurf design/flaggen-einstellungen.html)."""
        from boxenfunk.overlay.widgets import FLAG_KINDS, SIM_SEQUENCE

        self.preview.sim = {"gelb", "blau", "pit"}
        self._seq = list(SIM_SEQUENCE)
        self._seq_i = -1
        self.seq_timer = QTimer(self)
        self.seq_timer.setSingleShot(True)
        self.seq_timer.timeout.connect(self._seq_next)
        row = QHBoxLayout()
        row.setSpacing(4)
        row.addWidget(_lab("Simulation:", "note"))
        for k, name, why in FLAG_KINDS:
            b = QPushButton(name)
            b.setObjectName("segb")
            b.setProperty("pos", "only")
            b.setCheckable(True)
            b.setChecked(k in self.preview.sim)
            b.setToolTip(why)
            b.clicked.connect(lambda on, kk=k: self._sim_toggle(kk, on))
            row.addWidget(b)
            self.sim_buttons[k] = b
        self.seq_btn = QPushButton("▶ Ablauf")
        self.seq_btn.setObjectName("segb")
        self.seq_btn.setProperty("pos", "only")
        self.seq_btn.setToolTip("Eine Runde mit Grün, Gelb, Blau, Box, letzter Runde und Ziel")
        self.seq_btn.clicked.connect(self._seq_start)
        row.addSpacing(8)
        row.addWidget(self.seq_btn)
        row.addStretch(1)
        return row

    def _sim_set(self, kinds: set) -> None:
        self.preview.sim = set(kinds)
        for k, b in self.sim_buttons.items():
            b.blockSignals(True)
            b.setChecked(k in kinds)
            b.blockSignals(False)
        self.step(advance=False)

    def _sim_toggle(self, k: str, on: bool) -> None:
        self.seq_timer.stop()
        kinds = set(self.preview.sim or ())
        kinds.add(k) if on else kinds.discard(k)
        self._sim_set(kinds)

    def _seq_start(self) -> None:
        self._seq_i = -1
        self._seq_next()

    def _seq_next(self) -> None:
        self._seq_i += 1
        if self._seq_i >= len(self._seq):
            self._sim_set({"gelb", "blau", "pit"})
            return
        kinds, dur = self._seq[self._seq_i]
        self._sim_set({k for k in kinds if self.sim_buttons[k].isEnabled()})
        self.seq_timer.start(int(dur * 1000))

    def _preview_opts(self) -> None:
        vals = self.ctl.widget_opts(self.o.key, self.game, self.sit)
        self.preview.set_opts(vals)
        scale, width = self.ctl.widget_size(self.o.key, self.game, self.sit)
        self.preview.set_scale(scale)
        self.preview.set_stretch(width, 1.0)
        self.step(advance=False)

    def _message(self) -> str:
        from boxenfunk.overlay.controller import PRESETS
        from boxenfunk.overlay.options import GAME_NAMES

        game = GAME_NAMES[self.game]
        if self.o.key == "reifen" and self.game == "iracing":
            return "Nur für LMU: iRacing liefert Reifentemperaturen nur in der Box."
        if self.sit == "zuschauen" and self.o.needs_driver:
            return (
                f"Beim Zuschauen nicht verfügbar. Fährt ein Teamkollege, liefert {game} diese "
                "Daten nicht. Das Widget bleibt ausgeblendet, bis du wieder selbst fährst."
            )
        if not self.ctl.is_shown(self.o.key, self.game, self.sit):
            return (
                f"Dieses Widget ist in der Situation „{dict(PRESETS)[self.sit]}“ ({game}) "
                "ausgeblendet."
            )
        return ""

    def step(self, advance: bool = True) -> None:
        demo = self.ctl.demo(quali=self.mode == "quali", game=self.game)
        if advance:
            demo.tick(0.1)
        if self.o.key == "delta" and self.preview.state is not demo.state:
            self._warm_delta(demo)
        if hasattr(self.preview, "preview_setup") and self.preview.state is not demo.state:
            self.preview.preview_setup(demo.state)
        self.pane.message = self._message()
        if self.pane.message:
            self.pane.set_pixmap(None)
            return
        self.preview.set_data(demo.state, demo.tracker)
        o = self.preview
        pm = QPixmap(max(1, o.width()), max(1, o.height()))
        pm.fill(Qt.GlobalColor.transparent)
        o.render(pm)
        self.pane.set_pixmap(pm)

    def _warm_delta(self, demo) -> None:
        """Delta-Vorschau: das Beispielrennen gut zwei Runden vorspulen, damit es schon
        Vergleichsrunden gibt (letzte Runde, Optimal, Feld), statt erst nach Minuten."""
        o = self.preview
        if o._ref()[1] is not None and o.trace.optimal_time is not None:
            return
        o.set_opts({**o.opts, "vergleich": "field"})  # alle Aufzeichnungen mitlaufen lassen
        L = demo.state.track_length or 5000.0
        start = demo.state.player_car().laps if demo.state.player_car() else 0
        for _ in range(4000):
            demo.tick(0.25)
            o.set_data(demo.state, demo.tracker)
            me = demo.state.player_car()
            if me is None or me.laps >= start + 3 and me.lap_dist > L * 0.4:
                break
        self._preview_opts_only()

    def _preview_opts_only(self) -> None:
        self.preview.set_opts(self.ctl.widget_opts(self.o.key, self.game, self.sit))

    def showEvent(self, e) -> None:  # noqa: N802
        # Beim Öffnen zeigt das Fenster, was gerade läuft
        self.game, self.sit = self.ctl.game, self.ctl.preset
        self.refresh_controls()
        self.timer.start()
        super().showEvent(e)

    def hideEvent(self, e) -> None:  # noqa: N802
        self.timer.stop()
        super().hideEvent(e)


def build_dialog(ctl: Controller, o: Overlay, parent: QWidget, anim_tab=None):
    """Einstellfenster eines Widgets bauen. Gibt (Dialog, Knopfleiste der Reiter) zurück."""
    d = SettingsDialog(ctl, o, parent, anim_tab)
    return d, d.tab_seg
