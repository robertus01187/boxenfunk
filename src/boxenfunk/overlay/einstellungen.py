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

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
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
QListWidget { background:#121417; border:1px solid #3a3f48; border-radius:4px; padding:3px; }
QListWidget::item { padding:4px 6px; border-radius:3px; }
QListWidget::item:selected { background:#2c3038; color:#ffffff; }
QDoubleSpinBox { background:#121417; border:1px solid #3a3f48; border-radius:4px; padding:5px 8px; }
QLabel#sub { color:#ffb21e; font-weight:700; font-size:12px; margin-top:8px; }
QPushButton#swatch { min-width:46px; max-width:46px; min-height:20px; padding:2px; }
QPushButton#tiny { padding:2px 7px; font-size:12px; }
QFrame#prevbox { background:#16181c; border:1px solid #3a3f48; border-radius:6px; }
QFrame#prevbox QLabel { background:transparent; }
"""


class OrderList(QListWidget):
    """Bausteine: Haken = zeigen, ziehen = Reihenfolge (wie die Bausteinleisten im Entwurf)."""

    def __init__(self, opt: Opt, value: list[str], on_change) -> None:
        super().__init__()
        self.opt = opt
        self._on_change = on_change
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.fill(value)
        self.itemChanged.connect(lambda _i: self._emit())
        self.model().rowsMoved.connect(lambda *_a: self._emit())
        n = len(opt.choices)
        self.setMinimumHeight(min(12, n) * 27 + 8)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def fill(self, value: list[str]) -> None:
        self.blockSignals(True)
        self.clear()
        names = {k: (name, tip) for k, name, tip in self.opt.choices}
        rest = [k for k, _, _ in self.opt.choices if k not in value]
        for k in [*value, *rest]:
            name, tip = names[k]
            it = QListWidgetItem(f"≡  {name}")
            it.setData(Qt.ItemDataRole.UserRole, k)
            it.setToolTip(tip)
            it.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsUserCheckable
                | Qt.ItemFlag.ItemIsDragEnabled
            )
            it.setCheckState(Qt.CheckState.Checked if k in value else Qt.CheckState.Unchecked)
            self.addItem(it)
        self.blockSignals(False)

    def value(self) -> list[str]:
        out = []
        for i in range(self.count()):
            it = self.item(i)
            if it.checkState() == Qt.CheckState.Checked:
                out.append(it.data(Qt.ItemDataRole.UserRole))
        return out

    def _emit(self) -> None:
        QTimer.singleShot(0, lambda: self._on_change(self.value()))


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
        w = OrderList(opt, list(val or ()), setv)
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
        elif isinstance(w, OrderList):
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
