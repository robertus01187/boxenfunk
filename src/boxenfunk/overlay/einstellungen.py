"""Einstellfenster je Widget („Bearbeiten“ auf der Kachel im Startfenster).

Aufbau nach den Entwürfen aus dem Design-Thread (design/*-einstellungen.html): oben Reiter
(Allgemein, Kopfzeile, Fahrerzeile, …), darin die Einstellungen, rechts eine Vorschau mit
erfundenen Beispieldaten (overlay/demo.py), die jede Änderung sofort zeigt. Auf dem Bildschirm
ändert sich das Widget gleichzeitig mit.

Welche Einstellungen es gibt, steht beim Widget selbst (``OPTIONS`` in overlay/widgets.py);
dieses Modul baut daraus nur die Bedienelemente.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QMimeData, QPoint, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QDrag, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from boxenfunk.overlay.base import Overlay
from boxenfunk.overlay.options import Opt

if TYPE_CHECKING:
    from boxenfunk.overlay.controller import Controller

DIALOG_STYLE = """
QLabel#chip { background:#111418; color:#ffffff; border:1px solid rgba(255,255,255,51); border-radius:3px;
  padding:3px 7px; font-weight:600; font-size:13px; }
QLabel#chip:hover { border-color:#9cc2ff; }
QLabel#chip[dragging="true"] { color:rgba(255,255,255,102); border-style:dashed; }
QFrame#chippool { border:1.5px dashed rgba(255,255,255,170); border-radius:3px; background:transparent; }
QFrame#chipact { border:1px solid #3a3f48; border-radius:3px; background:#121417; }
QFrame#chippool[over="true"], QFrame#chipact[over="true"] { background:rgba(255,255,255,34); }
QLabel#chipempty { color:rgba(255,255,255,170); font-size:11px; font-weight:700; background:transparent; }
QLabel#chiplabel { color:#c9ced6; font-size:12px; }
QDoubleSpinBox { background:#121417; border:1px solid #3a3f48; border-radius:4px; padding:5px 8px; }
QLabel#sub { color:#ffb21e; font-weight:700; font-size:12px; margin-top:8px; }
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
        if self._press is None:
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
        rest = [k for k, _, _ in self.opt.choices if k not in self._val]
        for zone, keys in ((self.pool, rest), (self.act, self._val)):
            if not keys:
                zone.flow.addWidget(zone.empty)
                zone.empty.show()
            for k in keys:
                c = Chip(self, k, *names[k])
                zone.flow.addWidget(c)
                c.show()
            zone.updateGeometry()

    def drop(self, key: str, active: bool, at: int | None) -> None:
        """Baustein ``key`` in die Reihe (an Stelle ``at``) oder in die Ablage legen."""
        if key not in [c[0] for c in self.opt.choices]:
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


class PreviewPane(QWidget):
    """Zeigt eine Kopie des Widgets mit Beispieldaten auf Karo-Grund (= durchsichtig)."""

    def __init__(self, overlay: Overlay) -> None:
        super().__init__()
        self.overlay = overlay
        self.pm: QPixmap | None = None
        self.setMinimumSize(360, 260)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(440, 340)

    def refresh(self) -> None:
        o = self.overlay
        w, h = max(1, o.width()), max(1, o.height())
        pm = QPixmap(w, h)
        pm.fill(Qt.GlobalColor.transparent)
        o.render(pm)
        self.pm = pm
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        # Karo-Grund wie im Entwurf: hier sieht man später das Spiel
        sq = 12
        for i in range(0, self.width() // sq + 1):
            for j in range(0, self.height() // sq + 1):
                p.fillRect(
                    i * sq,
                    j * sq,
                    sq,
                    sq,
                    QColor("#3f78bd") if (i + j) % 2 else QColor("#3a6fae"),
                )
        if self.pm is not None and not self.pm.isNull():
            pw, ph = self.pm.width(), self.pm.height()
            k = min(1.0, (self.width() - 20) / pw, (self.height() - 20) / ph)
            tw, th = pw * k, ph * k
            p.drawPixmap(
                QRectF((self.width() - tw) / 2, (self.height() - th) / 2, tw, th),
                self.pm,
                QRectF(0, 0, pw, ph),
            )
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


def _control(ctl: Controller, o: Overlay, opt: Opt, dialog: QWidget) -> QWidget:
    """Bedienelement für eine Einstellung; Änderungen gehen sofort an den Controller."""
    val = o.opts.get(opt.key)

    def setv(v) -> None:
        ctl.set_widget_opt(o.key, opt.key, v)

    if opt.kind == "bool":
        from boxenfunk.overlay.startfenster import Toggle

        w = Toggle()
        w.setChecked(bool(val))
        w.toggled.connect(lambda on: setv(bool(on)))
    elif opt.kind == "choice":
        w = QComboBox()
        for v, label in opt.choices:
            w.addItem(label, v)
        w.setCurrentIndex(max(0, w.findData(val)))
        w.currentIndexChanged.connect(lambda _i, ww=w: setv(ww.currentData()))
    elif opt.kind == "int":
        w = QSpinBox()
        w.setRange(int(opt.lo), int(opt.hi))
        w.setSingleStep(int(opt.step) or 1)
        w.setSuffix(opt.suffix)
        w.setValue(int(val))
        w.valueChanged.connect(lambda v: setv(int(v)))
    elif opt.kind == "float":
        w = QDoubleSpinBox()
        w.setRange(float(opt.lo), float(opt.hi))
        w.setSingleStep(float(opt.step))
        w.setDecimals(1 if opt.step >= 0.1 else 2)
        w.setSuffix(opt.suffix)
        w.setValue(float(val))
        w.valueChanged.connect(lambda v: setv(round(float(v), 2)))
    elif opt.kind == "slider":
        w = QWidget()
        hl = QHBoxLayout(w)
        hl.setContentsMargins(0, 0, 0, 0)
        sl = QSlider(Qt.Orientation.Horizontal)
        sl.setRange(int(opt.lo), int(opt.hi))
        sl.setValue(int(val))
        num = _lab(f"{int(val)}{opt.suffix}")
        num.setMinimumWidth(52)
        sl.valueChanged.connect(lambda v, n=num: (n.setText(f"{v}{opt.suffix}"), setv(int(v))))
        hl.addWidget(sl, 1)
        hl.addWidget(num)
        w.slider = sl  # für Tests und Zurücksetzen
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
    """Bedienelement auf einen Wert stellen, ohne erneut zu speichern (Zurücksetzen)."""
    w.blockSignals(True)
    try:
        if isinstance(w, QCheckBox):
            w.setChecked(bool(val))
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
            w.findChild(QLabel).setText(f"{int(val)}{opt.suffix}")
    finally:
        w.blockSignals(False)


def _tab_page(ctl: Controller, o: Overlay, opts: list[Opt], dialog: QWidget, controls: dict):
    page = QWidget()
    lay = QVBoxLayout(page)
    lay.setContentsMargins(12, 10, 12, 10)
    grid = QGridLayout()
    grid.setColumnStretch(1, 1)
    grid.setHorizontalSpacing(12)
    grid.setVerticalSpacing(6)
    row = 0
    group = None
    notes = []
    for opt in opts:
        if opt.group and opt.group != group:
            group = opt.group
            grid.addWidget(_lab(group, "sub"), row, 0, 1, 2)
            row += 1
        w = _control(ctl, o, opt, dialog)
        controls[opt.key] = w
        if opt.kind == "order":
            grid.addWidget(_lab(f"<b>{opt.label}</b>"), row, 0, 1, 2)
            row += 1
            grid.addWidget(w, row, 0, 1, 2)
            row += 1
            if opt.note:
                grid.addWidget(_hint(opt.note), row, 0, 1, 2)
                row += 1
            continue
        lb = _lab(opt.label)
        if opt.hint:
            lb.setToolTip(opt.hint)
        grid.addWidget(lb, row, 0)
        grid.addWidget(w, row, 1)
        row += 1
        if opt.note:
            notes.append(opt.note)
    lay.addLayout(grid)
    for n in notes:
        lay.addWidget(_hint(n))
    lay.addStretch(1)
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setWidget(page)
    return sa


EXTRA_NOTES = {
    "standings": "Spaltenbreiten: „Overlay verschieben“, dann auf den Bleistift oben rechts am "
    "Standings klicken und die gestrichelten Linien ziehen.",
    "relative": "Die Fahrerzeile ist fest: Platz · Startnummer · Name · Marke · Abstand.",
}


def build_dialog(ctl: Controller, o: Overlay, parent: QWidget, anim_tab=None):
    """Einstellfenster eines Widgets bauen. Gibt (Dialog, Reiter) zurück."""
    d = QDialog(parent)
    d.setWindowTitle(f"{o.title} – Einstellungen (LMU)")
    d.setStyleSheet(parent.styleSheet() + DIALOG_STYLE)
    outer = QVBoxLayout(d)
    body = QHBoxLayout()
    outer.addLayout(body, 1)

    tabs = QTabWidget()
    controls: dict[str, QWidget] = {}
    by_tab: dict[str, list[Opt]] = {}
    for opt in o.OPTIONS:
        by_tab.setdefault(opt.tab, []).append(opt)
    for name, opts in by_tab.items():
        tabs.addTab(_tab_page(ctl, o, opts, d, controls), name.replace("&", "&&"))
    if anim_tab is not None:
        tabs.addTab(anim_tab, "Animation")
    left = QVBoxLayout()
    left.addWidget(tabs, 1)
    if o.key in EXTRA_NOTES:
        left.addWidget(_hint(EXTRA_NOTES[o.key]))
    if o.key == "standings":
        reset_cols = QPushButton("Spaltenbreiten zurücksetzen")
        reset_cols.clicked.connect(ctl._reset_columns)
        hb = QHBoxLayout()
        hb.addWidget(reset_cols)
        hb.addStretch(1)
        left.addLayout(hb)
    body.addLayout(left, 3)

    # Vorschau: eigene Kopie des Widgets mit Beispieldaten
    box = QFrame()
    box.setObjectName("prevbox")
    bl = QVBoxLayout(box)
    bl.addWidget(_lab("<b>Vorschau</b> · Beispieldaten"))
    prev_overlay = type(o)(1.0, o.logos) if hasattr(o, "logos") else type(o)(1.0)
    prev_overlay.show_samples = True  # Flaggen: Beispiel-Kacheln, auch wenn gerade keine gilt
    if hasattr(o, "col_widths"):
        prev_overlay.col_widths = o.col_widths  # gleiche Spaltenbreiten wie auf dem Bildschirm
    prev_overlay.set_opts(o.opts)
    pane = PreviewPane(prev_overlay)
    bl.addWidget(pane, 1)
    bl.addWidget(
        _hint(
            "Erfundenes Rennen, damit du die Wirkung auch ohne LMU siehst. Auf dem Bildschirm "
            "ändert sich das echte Widget gleich mit. Position und Größe stellst du mit "
            "„Overlay verschieben“ ein."
        )
    )
    body.addWidget(box, 2)

    foot = QHBoxLayout()
    reset = QPushButton("Alles zurücksetzen")
    reset.setToolTip("Alle Einstellungen dieses Widgets auf Standard")
    reset.clicked.connect(lambda: ctl.reset_widget_opts(o.key))
    foot.addWidget(reset)
    foot.addStretch(1)
    close = QPushButton("Schließen")
    close.clicked.connect(d.accept)
    foot.addWidget(close)
    outer.addLayout(foot)
    d.resize(1120, 660)

    # Vorschau laufen lassen, solange das Fenster offen ist
    timer = QTimer(d)
    timer.setInterval(100)

    def step() -> None:
        demo = ctl.demo()
        demo.tick(0.1)
        prev_overlay.set_data(demo.state, demo.tracker)
        pane.refresh()

    timer.timeout.connect(step)
    d.showEvent = lambda _e: (step(), timer.start())  # type: ignore[method-assign]
    d.hideEvent = lambda _e: timer.stop()  # type: ignore[method-assign]
    d.controls = controls  # type: ignore[attr-defined]
    d.preview = prev_overlay  # type: ignore[attr-defined]
    d.pane = pane  # type: ignore[attr-defined]
    d.refresh_controls = lambda: [  # type: ignore[attr-defined]
        _set_control(w, next(x for x in o.OPTIONS if x.key == k), o.opts.get(k))
        for k, w in controls.items()
    ]
    return d, tabs
