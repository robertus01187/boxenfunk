"""Startfenster der App nach dem abgenommenen Entwurf (design/app-startfenster.html, Grundriss A).

Aufbau: Kopf mit Logo und Version, Seitenleiste (Spiel, Bereiche Widgets/Voreinstellungen/
Einstellungen, Spielstatus, „Overlay verschieben“), rechts der Inhalt.

- Widgets: eine Kachel je Widget mit kleiner Vorschau, Schalter an/aus, Buchstaben für die
  Situationen (T Training, Q Quali, R Rennen, Z Zuschauen; anklickbar) und „Bearbeiten“.
  „Bearbeiten“ öffnet die Einstellungen des Widgets, soweit es sie schon gibt.
- Voreinstellungen: die vier Situationen, welche gerade aktiv ist, welche bearbeitet wird.
- Einstellungen: Style, Zuschauen, Aufnahme, Updates, Autostart, Logo-Ordner, Tasten.

Die Logik (Speichern, Voreinstellungen, Datenschleife) bleibt im Controller; dieses Modul baut
nur die Oberfläche und hängt die Bedienelemente unter ihren bisherigen Namen an den Controller.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from boxenfunk import __version__
from boxenfunk.overlay import base, system
from boxenfunk.overlay import style as style_mod
from boxenfunk.overlay.anim import KINDS as ANIM_KINDS
from boxenfunk.overlay.anim import TEMPOS as ANIM_TEMPOS
from boxenfunk.overlay.anim_preview import AnimPreview
from boxenfunk.overlay.stilkarten import StyleCards
from boxenfunk.overlay.style import class_color

if TYPE_CHECKING:
    from boxenfunk.overlay.controller import Controller

# Situationen mit Buchstaben (wie im Entwurf; „Z“ statt W/G, weil Boxenfunk „Zuschauen“ kennt)
SIT_LETTERS = {
    "training": "T",
    "quali": "Q",
    "rennen": "R",
    "wiederholung": "W",
    "garage": "G",
    "zuschauen": "Z",
}

# Was jedes Widget kann (Kurztext unter dem Namen)
WIDGET_INFO = {
    "standings": "Klassement mit Abständen, Stint, VE",
    "relative": "Autos direkt vor und hinter dir",
    "delta": "Zeit zur Bestrunde",
    "inputs": "Gas, Bremse, Gang, ABS/TC",
    "energie": "VE und Sprit, Nachtanken",
    "spritrechner": "Verbrauch, BOX-Menge",
    "flaggen": "Gelb, Blau, FCY, Box",
    "reifen": "Temperatur, Abnutzung, Druck",
    "wetter": "Himmel, Temperaturen, Wind, Grip",
    "cod": "Platz nach dem Boxenstopp",
    "strategie": "Boxenfenster, Stopps, Fahrerplan",
}

START_STYLE = """
QWidget { background:#1b1d21; color:#e9ecf1; font-family:'Segoe UI',sans-serif; font-size:13px; }
QFrame#top { background:#16181c; border-bottom:1px solid #3a3f48; }
QLabel#logo { font-size:17px; font-weight:700; letter-spacing:1px; background:transparent; }
QLabel#ver { color:#9aa3b0; font-size:11px; font-weight:600; border:1px solid #3a3f48;
  border-radius:8px; padding:1px 7px; background:transparent; }
QFrame#side { background:#16181c; border-right:1px solid #3a3f48; }
QFrame#side QLabel { background:transparent; }
QLabel#lab { color:#9aa3b0; font-size:11px; font-weight:700; letter-spacing:1px; margin-top:8px; }
QPushButton#nav { background:transparent; border:0; text-align:left; padding:9px 10px;
  border-radius:5px; font-weight:600; font-size:14px; color:#9aa3b0; }
QPushButton#nav:hover { color:#e9ecf1; }
QPushButton#nav:checked { background:#2c3038; color:#e9ecf1; border-left:3px solid #5f86d1; }
QPushButton#seg { background:#2c3038; border:1px solid #3a3f48; border-radius:0; padding:6px 14px;
  font-weight:600; }
QPushButton#seg:checked { background:#4a6fb3; border-color:#4a6fb3; }
QPushButton#seg:disabled { color:#5b616b; }
QFrame#gstat { background:#23262c; border:1px solid #3a3f48; border-radius:6px; }
QFrame#gstat QLabel { background:transparent; }
QLabel#status { color:#9aa3b0; font-size:12px; }
QLabel#h2 { font-size:20px; font-weight:700; }
QLabel#hint { color:#9aa3b0; font-size:12px; }
QPushButton { background:#2c3038; border:1px solid #3a3f48; border-radius:4px; padding:6px 12px;
  font-weight:600; }
QPushButton:checked { background:#4a6fb3; border-color:#4a6fb3; }
QPushButton:hover { border-color:#6f9fd6; }
QPushButton:disabled { color:#6b717b; }
QFrame#side QPushButton#pri, QPushButton#pri { background:#4a6fb3; border-color:#4a6fb3; padding:9px 12px; font-size:14px; }
QFrame#side QPushButton#pri:checked, QPushButton#pri:checked { background:#ffb21e; border-color:#ffb21e; color:#111; }
QToolButton#stylecard { background:#23262c; border:2px solid #3a3f48; border-radius:8px;
  padding:6px; font-weight:600; }
QToolButton#stylecard:hover { border-color:#6f9fd6; }
QToolButton#stylecard:checked { border-color:#ffb21e; }
QPushButton#sm { padding:4px 9px; font-size:12px; }
QPushButton#sit { padding:0; min-width:22px; max-width:22px; min-height:20px; max-height:20px;
  font-size:11px; font-weight:700; border-radius:3px; background:rgba(255,255,255,13); color:rgba(255,255,255,85);
  border:1px solid transparent; }
QPushButton#sit:checked { background:#2b4a80; color:#ffffff; border-color:#4a6fb3; }
QFrame#card { background:#23262c; border:1px solid #3a3f48; border-radius:7px; }
QFrame#card QLabel, QFrame#card QCheckBox { background:transparent; }
QLabel#cname { font-size:15px; font-weight:700; }
QFrame#prow QLabel#pill, QLabel#pill { background:#1f5a32; color:#bff5cc; border-radius:8px; padding:1px 8px;
  font-size:11px; font-weight:700; }
QFrame#prow QLabel#pilledit, QLabel#pilledit { background:#4a3a12; color:#ffd88a; border-radius:8px; padding:1px 8px;
  font-size:11px; font-weight:700; }
QFrame#prow { background:#23262c; border:1px solid #3a3f48; border-radius:6px; }
QFrame#prow QLabel { background:transparent; }
QComboBox, QSpinBox { background:#121417; border:1px solid #3a3f48; border-radius:4px; padding:5px 8px; }
QCheckBox { spacing:8px; padding:3px 0; }
QGroupBox { border:1px solid #3a3f48; border-radius:6px; margin-top:14px; padding:10px 8px 8px; }
QGroupBox::title { subcontrol-origin:margin; left:10px; padding:0 4px; font-weight:700; }
QTabWidget::pane { border:1px solid #3a3f48; border-radius:4px; top:-1px; }
QTabBar::tab { background:#23262c; border:1px solid #3a3f48; padding:6px 14px; margin-right:2px;
  border-top-left-radius:4px; border-top-right-radius:4px; }
QTabBar::tab:selected { background:#2c3038; border-bottom-color:#2c3038; color:#ffffff; }
QScrollArea { border:0; }
"""


class Toggle(QCheckBox):
    """Schalter an/aus wie im Entwurf (grün = an). Verhält sich wie eine Checkbox."""

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(40, 22)

    def hitButton(self, pos) -> bool:  # noqa: N802
        return self.rect().contains(pos)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(1, 1, 38, 20)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#3ddc54") if self.isChecked() else QColor("#4a4f58"))
        p.drawRoundedRect(r, 10, 10)
        p.setBrush(QColor("#ffffff"))
        x = r.right() - 18 if self.isChecked() else r.left() + 2
        p.drawEllipse(QRectF(x, r.top() + 2, 16, 16))
        p.end()


class WidgetThumb(QWidget):
    """Kleine Vorschau eines Widgets auf Karo-Grund, in den Farben des aktiven Styles."""

    def __init__(self, key: str) -> None:
        super().__init__()
        self.key = key
        self.dim = False
        self.setFixedHeight(96)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        p.fillRect(self.rect(), QColor("#3f78bd"))
        p.setPen(QPen(QColor(255, 255, 255, 60), 2))
        for i in range(-int(h), int(w), 22):
            p.drawLine(QPointF(i, h), QPointF(i + h, 0))
            p.drawLine(QPointF(i, 0), QPointF(i + h, h))
        if self.dim:
            p.setOpacity(0.35)
        getattr(self, f"_{self.key}", self._box)(p, w, h)
        p.end()

    # Hilfen
    def _panel(self, p: QPainter, x, y, w, h) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(base.PANEL_BG)
        p.drawRoundedRect(QRectF(x, y, w, h), 3, 3)

    def _txt(self, p, x, y, w, h, s, col, size=9, align=Qt.AlignmentFlag.AlignLeft, bold=600):
        p.setFont(base.ov_font(size, bold))
        base.text(p, x, y, w, h, s, col, align)

    def _box(self, p: QPainter, w, h) -> None:
        self._panel(p, w / 2 - 60, h / 2 - 20, 120, 40)

    def _standings(self, p: QPainter, w, h) -> None:
        x0, bw = w / 2 - 78, 156
        rows = [("1", "J. Weidner", "+7", 0), ("2", "M. Laine", "+9", 0), ("7", "Du", "+5", 1)]
        rows.append(("8", "D. Volkov", "−14", 0))
        cc = class_color("GT3")
        for i, (pos, name, d, me) in enumerate(rows):
            y = 18 + i * 15
            bg = base.ME_BG if me else (base.ROW_A if i % 2 == 0 else base.ROW_B)
            p.fillRect(QRectF(x0, y, bw, 15), bg)
            pcol = base.WHITE
            if style_mod.current.pos == "filled":
                p.fillRect(QRectF(x0, y, 16, 15), cc)
                pcol = QColor("#111")
            elif style_mod.current.pos == "class":
                pcol = cc
            elif style_mod.current.pos == "strip":
                p.fillRect(QRectF(x0, y, 16, 15), QColor(255, 255, 255, 30))
            elif me:
                p.fillRect(QRectF(x0, y, 3, 15), base.ME_BAR)
            self._txt(p, x0, y, 14, 15, pos, pcol, align=Qt.AlignmentFlag.AlignRight)
            self._txt(p, x0 + 22, y, 90, 15, name, base.WHITE)
            col = base.GAIN if d.startswith("+") else base.LOSS
            self._txt(p, x0, y, bw - 5, 15, d, col, align=Qt.AlignmentFlag.AlignRight)

    def _relative(self, p: QPainter, w, h) -> None:
        x0, bw = w / 2 - 72, 144
        rows = [("#51 L. Bianchi", "−2.1", 0), ("#92 M. Weber", "−0.6", 0), ("#64 Du", "0.0", 1)]
        rows.append(("#33 J. Holt", "+0.9", 0))
        for i, (name, d, me) in enumerate(rows):
            y = 18 + i * 15
            bg = base.REL_ME_BG if me else (base.ROW_A if i % 2 == 0 else base.ROW_B)
            p.fillRect(QRectF(x0, y, bw, 15), bg)
            self._txt(p, x0 + 6, y, 100, 15, name, base.WHITE)
            self._txt(p, x0, y, bw - 5, 15, d, base.WHITE, align=Qt.AlignmentFlag.AlignRight)

    def _delta(self, p: QPainter, w, h) -> None:
        x0 = w / 2 - 70
        self._panel(p, x0, 24, 140, 48)
        self._txt(p, x0, 26, 140, 22, "−0.214", base.GAIN, 15, Qt.AlignmentFlag.AlignHCenter, 700)
        p.fillRect(QRectF(x0 + 10, 54, 120, 6), QColor(255, 255, 255, 34))
        p.fillRect(QRectF(x0 + 70 - 26, 54, 26, 6), base.GAIN)
        p.fillRect(QRectF(x0 + 69, 51, 2, 12), base.WHITE)

    def _inputs(self, p: QPainter, w, h) -> None:
        x0 = w / 2 - 80
        self._panel(p, x0, 22, 160, 52)
        th = [(0, 46), (18, 46), (30, 12), (58, 12), (60, 46), (78, 46), (92, 16), (120, 10)]
        br = [(0, 46), (58, 46), (60, 14), (70, 24), (78, 46), (120, 46)]
        for pts, col in ((th, base.THROTTLE), (br, base.BRAKE)):
            p.setPen(QPen(col, 2))
            p.drawPolyline(QPolygonF([QPointF(x0 + 6 + a, 22 + b) for a, b in pts]))
        self._txt(p, x0 + 128, 22, 30, 52, "4", base.WHITE, 17, Qt.AlignmentFlag.AlignHCenter, 700)

    def _energie(self, p: QPainter, w, h) -> None:
        x0 = w / 2 - 70
        self._panel(p, x0, 22, 140, 52)
        for i, (lab, frac, col, val) in enumerate(
            (("VE", 0.63, base.VE_BLUE, "63%"), ("SPRIT", 0.58, base.ORANGE, "42.6 L"))
        ):
            y = 28 + i * 22
            self._txt(p, x0 + 6, y, 40, 16, lab, base.WHITE)
            p.fillRect(QRectF(x0 + 42, y + 6, 50, 4), QColor(255, 255, 255, 34))
            p.fillRect(QRectF(x0 + 42, y + 6, 50 * frac, 4), col)
            self._txt(p, x0, y, 134, 16, val, base.WHITE, align=Qt.AlignmentFlag.AlignRight)

    def _spritrechner(self, p: QPainter, w, h) -> None:
        x0 = w / 2 - 74
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(base.FC_BG)
        p.drawRoundedRect(QRectF(x0, 16, 148, 64), 3, 3)
        rows = (("Ø", base.RED, "3.19"), ("QUALI", base.OB, "3.31"), ("LAST", base.GAIN, "3.27"))
        for i, (lab, col, v) in enumerate(rows):
            y = 20 + i * 14
            p.fillRect(QRectF(x0 + 5, y + 3, 2, 8), col)
            self._txt(p, x0 + 11, y, 50, 14, lab, base.WHITE, 8)
            self._txt(p, x0, y, 140, 14, v, base.WHITE, 8, Qt.AlignmentFlag.AlignRight)
        p.fillRect(QRectF(x0 + 6, 66, 6, 6), base.RED)
        self._txt(p, x0 + 16, 62, 120, 14, "BOX  +65.0 L", QColor("#f5b335"), 8)

    def _flaggen(self, p: QPainter, w, h) -> None:
        x0 = w / 2 - 66
        for i, (col, ink, s) in enumerate(
            (
                (QColor("#ffd21f"), QColor("#1d1700"), "GELB S2"),
                (QColor("#2f7dff"), base.WHITE, "BLAU"),
            )
        ):
            y = 22 + i * 27
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(x0, y, 132, 23), 3, 3)
            self._txt(p, x0, y, 132, 23, s, ink, 10, Qt.AlignmentFlag.AlignHCenter, 700)

    def _cod(self, p: QPainter, w, h) -> None:
        import math

        x0 = w / 2 - 70
        self._panel(p, x0, 8, 140, 80)
        cx, cy, r = x0 + 40, 48, 28
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 40), 5))
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.setPen(QPen(QColor(226, 73, 59, 110), 5))
        p.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), 30 * 16, 70 * 16)
        for f, c in ((0.1, "#1fbf4a"), (0.35, "#1fbf4a"), (0.55, "#e2493b"), (0.8, "#1fbf4a")):
            a = f * math.tau - math.pi / 2
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(c))
            p.drawEllipse(QPointF(cx + r * math.cos(a), cy + r * math.sin(a)), 3, 3)
        p.setBrush(base.WHITE)
        p.drawEllipse(QPointF(cx + r * math.cos(-0.35), cy + r * math.sin(-0.35)), 4, 4)
        self._txt(
            p, cx - 20, cy - 9, 40, 18, "P7", base.WHITE, 11, Qt.AlignmentFlag.AlignHCenter, 700
        )
        self._txt(p, x0 + 76, 22, 60, 14, "RAUS AUF", base.DIM, 8, bold=700)
        self._txt(p, x0 + 76, 36, 60, 24, "P7", base.WHITE, 16, bold=700)
        self._txt(p, x0 + 76, 60, 60, 14, "−2,4 s", base.WHITE, 9)

    def _strategie(self, p: QPainter, w, h) -> None:
        x0 = w / 2 - 78
        self._panel(p, x0, 12, 156, 72)
        stints = (
            ("#4fc3f7", 38, 130),
            ("#ffb21e", 38, 255),
            ("#b388ff", 36, 110),
            ("#4fc3f7", 32, 110),
        )
        x = x0 + 6
        for c, bw, a in stints:
            col = QColor(c)
            col.setAlpha(a)
            p.fillRect(QRectF(x, 18, bw - 1, 13), col)
            x += bw
        p.fillRect(QRectF(x0 + 62, 17, 2, 15), base.WHITE)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#3ddc54"), 1.5))
        p.drawRect(QRectF(x0 + 72, 18, 12, 13))
        self._txt(p, x0 + 6, 36, 80, 14, "STOPP", base.DIM, 8)
        r = Qt.AlignmentFlag.AlignRight
        self._txt(p, x0, 35, 150, 16, "Runde 23–26", QColor("#3ddc54"), 11, r, 700)
        self._txt(p, x0 + 6, 52, 80, 14, "STANDZEIT", base.DIM, 8)
        self._txt(p, x0, 52, 150, 14, "≈ 52 s", base.WHITE, 10, r, 700)
        self._txt(p, x0 + 6, 67, 80, 14, "DANACH", base.DIM, 8)
        self._txt(p, x0, 67, 150, 14, "P11", base.WHITE, 10, r, 700)

    def _wetter(self, p: QPainter, w, h) -> None:
        x0 = w / 2 - 78
        self._panel(p, x0, 22, 156, 52)
        self._txt(p, x0 + 8, 26, 100, 16, "Bewölkt", base.WHITE)
        self._txt(p, x0, 26, 148, 16, "GRIP HOCH", base.DIM, 8, Qt.AlignmentFlag.AlignRight)
        for i, (val, lab) in enumerate((("26°", "LUFT"), ("32°", "STRECKE"), ("0 %", "NÄSSE"))):
            x = x0 + 8 + i * 48
            self._txt(p, x, 42, 46, 16, val, base.WHITE, 11, bold=700)
            self._txt(p, x, 57, 46, 12, lab, base.DIM, 7)

    def _reifen(self, p: QPainter, w, h) -> None:
        x0 = w / 2 - 50
        self._panel(p, x0, 14, 100, 68)
        temps = (("#3aa65a", "84°"), ("#3aa65a", "88°"), ("#3a78d6", "68°"), ("#d64a3a", "104°"))
        for i, (c, t) in enumerate(temps):
            r = QRectF(x0 + 6 + (i % 2) * 46, 20 + (i // 2) * 30, 42, 26)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor(c)))
            p.drawRoundedRect(r, 3, 3)
            self._txt(
                p,
                r.x(),
                r.y(),
                r.width(),
                r.height(),
                t,
                base.WHITE,
                10,
                Qt.AlignmentFlag.AlignHCenter,
                700,
            )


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


def build(ctl: Controller) -> QWidget:
    """Startfenster bauen und die Bedienelemente an den Controller hängen."""
    w = QWidget()
    w.setObjectName("control")
    w.setWindowTitle(f"Boxenfunk {__version__}")
    w.setStyleSheet(START_STYLE)
    outer = QVBoxLayout(w)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)

    # Kopf: Logo und Version
    top = QFrame()
    top.setObjectName("top")
    tl = QHBoxLayout(top)
    tl.setContentsMargins(14, 8, 14, 8)
    logo = _lab('BOXEN<span style="color:#ffb21e">FUNK</span>', "logo")
    logo.setTextFormat(Qt.TextFormat.RichText)
    tl.addWidget(logo)
    tl.addWidget(_lab(f"v{__version__}", "ver"))
    tl.addStretch(1)
    outer.addWidget(top)

    shell = QHBoxLayout()
    shell.setSpacing(0)
    outer.addLayout(shell, 1)

    # Seitenleiste
    side = QFrame()
    side.setObjectName("side")
    side.setFixedWidth(224)
    sl = QVBoxLayout(side)
    sl.setContentsMargins(12, 12, 12, 14)
    sl.setSpacing(6)
    sl.addWidget(_lab("SPIEL", "lab"))
    seg = QHBoxLayout()
    seg.setSpacing(0)
    ctl.game_buttons = {}
    for key, label in (("lmu", "LMU"), ("iracing", "iRacing")):
        b = QPushButton(label)
        b.setObjectName("seg")
        b.setCheckable(True)
        b.setToolTip(
            f"Voreinstellungen für {label} anzeigen und bearbeiten. Läuft ein Spiel, nimmt "
            "Boxenfunk automatisch dessen Voreinstellungen."
        )
        b.clicked.connect(lambda _on=False, g=key: ctl._choose_game(g))
        ctl.game_buttons[key] = b
        seg.addWidget(b)
    seg.addStretch(1)
    sl.addLayout(seg)
    sl.addWidget(_lab("BEREICHE", "lab"))
    ctl.pages = QStackedWidget()
    nav_grp = QButtonGroup(w)
    ctl.nav_buttons = {}
    for i, (key, label) in enumerate(
        (
            ("widgets", "▦  Widgets"),
            ("presets", "☰  Voreinstellungen"),
            ("settings", "⚙  Einstellungen"),
        )
    ):
        b = QPushButton(label)
        b.setObjectName("nav")
        b.setCheckable(True)
        b.setChecked(i == 0)
        b.clicked.connect(lambda _=False, n=i: ctl.pages.setCurrentIndex(n))
        nav_grp.addButton(b)
        ctl.nav_buttons[key] = b
        sl.addWidget(b)
    sl.addStretch(1)

    gstat = QFrame()
    gstat.setObjectName("gstat")
    gl = QVBoxLayout(gstat)
    gl.setContentsMargins(10, 8, 10, 8)
    gl.setSpacing(3)
    ctl.game_label = QLabel()
    ctl.game_label.setTextFormat(Qt.TextFormat.RichText)
    gl.addWidget(ctl.game_label)
    ctl.status = _lab("Starte …", "status")
    ctl.status.setWordWrap(True)
    gl.addWidget(ctl.status)
    ctl.preset_label = _lab("", "status")
    ctl.preset_label.setWordWrap(True)
    gl.addWidget(ctl.preset_label)
    sl.addWidget(gstat)

    eng = QPushButton("Renningenieur")
    eng.setToolTip(
        "Rennen als Seite im Browser auswerten: Stints, Fahrer, Rundenzeiten, Verbrauch, Boxenstopps"
    )
    eng.clicked.connect(ctl.open_engineer)
    ctl.engineer_btn = eng
    sl.addWidget(eng)
    ctl.move_btn = QPushButton("Overlay verschieben")
    ctl.move_btn.setObjectName("pri")
    ctl.move_btn.setCheckable(True)
    ctl.move_btn.toggled.connect(ctl._toggle_move)
    sl.addWidget(ctl.move_btn)
    keys = _hint("Widgets mit der Maus platzieren · Strg+F10\nOverlays ein/aus · F10")
    sl.addWidget(keys)
    shell.addWidget(side)

    ctl.pages.addWidget(_scroll(_widgets_page(ctl)))
    ctl.pages.addWidget(_scroll(_presets_page(ctl)))
    ctl.pages.addWidget(_scroll(_settings_page(ctl)))
    shell.addWidget(ctl.pages, 1)

    _build_dialogs(ctl, w)
    w.resize(1130, 760)  # breit genug für drei Kacheln nebeneinander
    return w


def _scroll(inner: QWidget) -> QScrollArea:
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setWidget(inner)
    return sa


def _head(title: str, sub: str) -> QVBoxLayout:
    v = QVBoxLayout()
    v.setSpacing(2)
    v.addWidget(_lab(title, "h2"))
    v.addWidget(_hint(sub))
    return v


# -- Seite Widgets --


def _widgets_page(ctl: Controller) -> QWidget:
    from boxenfunk.overlay.controller import PRESETS

    page = QWidget()
    lay = QVBoxLayout(page)
    lay.setContentsMargins(20, 18, 20, 18)
    lay.setSpacing(12)
    head = QHBoxLayout()
    ctl.widgets_ctx = _hint("")
    hv = _head("Widgets", "")
    hv.addWidget(ctl.widgets_ctx)
    head.addLayout(hv, 1)
    head.addWidget(_lab("Voreinstellung"))
    ctl.preset_box = QComboBox()
    ctl.preset_box.addItem("Automatisch (passend zur Situation)", "auto")
    for key, label in PRESETS:
        ctl.preset_box.addItem(f"{label} bearbeiten", key)
    ctl.preset_box.currentIndexChanged.connect(ctl._set_preset_mode)
    head.addWidget(ctl.preset_box)
    lay.addLayout(head)

    grid = QGridLayout()
    grid.setSpacing(12)
    ctl.checks = {}
    ctl.thumbs = {}
    ctl.sit_buttons = {}
    for n, o in enumerate(ctl.overlays):
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        th = WidgetThumb(o.key)
        ctl.thumbs[o.key] = th
        cl.addWidget(th)
        body = QVBoxLayout()
        body.setContentsMargins(11, 9, 11, 10)
        body.setSpacing(6)
        r1 = QHBoxLayout()
        r1.addWidget(_lab(o.title, "cname"), 1)
        sw = Toggle()
        sw.setChecked(ctl.enabled[o.key])
        sw.setToolTip(f"{o.title} ein/aus (in der aktiven Voreinstellung)")
        sw.toggled.connect(lambda on, k=o.key: ctl._toggle(k, on))
        ctl.checks[o.key] = sw
        r1.addWidget(sw)
        body.addLayout(r1)
        info = WIDGET_INFO.get(o.key, "")
        if o.needs_driver:
            info += " · nicht beim Zuschauen"
        body.addWidget(_hint(info))
        r2 = QHBoxLayout()
        r2.setSpacing(3)
        for sit, label in PRESETS:
            b = QPushButton(SIT_LETTERS[sit])
            b.setObjectName("sit")
            b.setCheckable(True)
            b.setToolTip(f"In „{label}“ zeigen")
            b.clicked.connect(lambda on, k=o.key, s=sit: ctl._set_sit(k, s, on))
            ctl.sit_buttons[(o.key, sit)] = b
            r2.addWidget(b)
        r2.addStretch(1)
        edit = QPushButton("Bearbeiten")
        edit.setObjectName("sm")
        edit.clicked.connect(lambda _=False, k=o.key: ctl._open_widget_settings(k))
        r2.addWidget(edit)
        body.addLayout(r2)
        cl.addLayout(body)
        grid.addWidget(card, n // 3, n % 3)
    for c in range(3):
        grid.setColumnStretch(c, 1)
    lay.addLayout(grid)
    lay.addWidget(
        _hint(
            "Buchstaben = Situationen: T Training · Q Quali · R Rennen · W Wiederholung · G Garage · "
            "Z Zuschauen (Teamauto). "
            "Blau = Widget dort sichtbar. Der Schalter gilt für die gerade aktive Voreinstellung."
        )
    )
    lay.addWidget(
        _hint(
            "LMU im Modus „Rahmenloses Fenster“ (Borderless) starten, sonst liegen die Overlays "
            "hinter dem Spiel. „Overlay verschieben“ drücken, Widgets mit der Maus ziehen und an der "
            "gelben Ecke unten rechts größer oder kleiner ziehen. Spaltenbreiten der Standings: im "
            "Verschiebe-Modus auf den Bleistift oben rechts klicken. Dieses Fenster schließen = "
            "Boxenfunk beenden; verkleinern lässt es weiterlaufen."
        )
    )
    lay.addStretch(1)
    return page


# -- Seite Voreinstellungen --


def _presets_page(ctl: Controller) -> QWidget:
    from boxenfunk.overlay.controller import PRESETS

    page = QWidget()
    lay = QVBoxLayout(page)
    lay.setContentsMargins(20, 18, 20, 18)
    lay.setSpacing(10)
    lay.addLayout(
        _head(
            "Voreinstellungen",
            "Für jede Situation merkt sich Boxenfunk, welche Widgets an sind, wo sie stehen und wie "
            "groß sie sind. Im Modus „Automatisch“ wird die passende beim Fahren von selbst geladen.",
        )
    )
    ctl.preset_rows = {}
    for key, label in PRESETS:
        row = QFrame()
        row.setObjectName("prow")
        rl = QHBoxLayout(row)
        rl.setContentsMargins(12, 8, 10, 8)
        name = _lab(f"<b>{label}</b>")
        name.setTextFormat(Qt.TextFormat.RichText)
        rl.addWidget(name)
        pill = _lab("aktiv", "pill")
        rl.addWidget(pill)
        rl.addStretch(1)
        count = _hint("")
        rl.addWidget(count)
        btn = QPushButton("Bearbeiten")
        btn.setObjectName("sm")
        btn.clicked.connect(lambda _=False, k=key: ctl._edit_preset(k))
        rl.addWidget(btn)
        ctl.preset_rows[key] = (pill, count, btn)
        lay.addWidget(row)
    auto = QPushButton("Wieder automatisch wählen")
    auto.clicked.connect(lambda: ctl._edit_preset("auto"))
    hb = QHBoxLayout()
    hb.addWidget(auto)
    hb.addStretch(1)
    lay.addLayout(hb)
    lay.addWidget(
        _hint(
            "„Bearbeiten“ hält eine Voreinstellung fest, damit du sie in Ruhe einrichten kannst "
            "(Widgets an/aus, verschieben, Größe). LMU und iRacing haben eigene Voreinstellungen "
            "(oben links umschalten); läuft ein Spiel, nimmt Boxenfunk automatisch dessen."
        )
    )
    lay.addStretch(1)
    return page


# -- Seite Einstellungen --


def _settings_page(ctl: Controller) -> QWidget:
    page = QWidget()
    lay = QVBoxLayout(page)
    lay.setContentsMargins(20, 18, 20, 18)
    lay.setSpacing(6)
    lay.addLayout(_head("Einstellungen", "Gilt für alle Widgets und Voreinstellungen."))

    # Aussehen
    g = QGroupBox("Aussehen")
    gl = QVBoxLayout(g)
    ctl.style_box = QComboBox(g)  # merkt sich die Auswahl; zu sehen sind die Karten darunter
    ctl.style_box.hide()
    for key in style_mod.ORDER:
        st = style_mod.STYLES[key]
        ctl.style_box.addItem(f"{st.name} – {st.hint}", key)
    ctl.style_box.setCurrentIndex(max(0, ctl.style_box.findData(style_mod.current.key)))
    ctl.style_box.currentIndexChanged.connect(ctl._set_style)
    cards = StyleCards()
    cards.select(style_mod.current.key)
    cards.chosen.connect(lambda k: ctl.style_box.setCurrentIndex(ctl.style_box.findData(k)))
    ctl.style_box.currentIndexChanged.connect(lambda _i: cards.select(ctl.style_box.currentData()))
    ctl.style_cards = cards
    gl.addWidget(cards)
    gl.addWidget(_hint("Farben, Schrift und Formen für alle Overlays. Wirkt sofort."))
    b = QPushButton("Stream-Look übernehmen")
    b.setToolTip(
        "Richtet alles wie in deinem Stream-Bild ein: Style „Stream“, Kopfzeilen und Spalten von "
        "Standings und Relative, Lizenz-Kästchen, Schaltblitze und Wetter an und so "
        "angeordnet wie im Bild. Für LMU und iRacing, alle Situationen außer Garage. "
        "Deine anderen Einstellungen bleiben."
    )
    b.clicked.connect(ctl.apply_stream_look)
    gl.addWidget(b)
    gl.addWidget(
        _hint(
            "Ein Klick richtet alles wie im Stream-Bild ein (Style, Kopfzeilen, Schaltblitze, "
            "Wetter, Anordnung). Deine anderen Einstellungen bleiben."
        )
    )
    lay.addWidget(g)

    # Teamrennen
    g = QGroupBox("Teamrennen")
    gl = QVBoxLayout(g)
    row = QHBoxLayout()
    row.addWidget(_lab("Beim Zuschauen folgen"))
    ctl.spec_box = QComboBox()
    ctl.spec_box.addItem("Meinem Teamauto (automatisch)", None)
    ctl.spec_box.currentIndexChanged.connect(ctl._set_spectate)
    ctl._spec_items = []
    row.addWidget(ctl.spec_box, 1)
    gl.addLayout(row)
    lay.addWidget(g)

    # Aufnahme
    g = QGroupBox("Aufnahme")
    gl = QVBoxLayout(g)
    row = QHBoxLayout()
    ctl.rec_btn = QPushButton("● Aufnahme starten")
    ctl.rec_btn.setCheckable(True)
    ctl.rec_btn.toggled.connect(ctl._toggle_recording)
    row.addWidget(ctl.rec_btn, 1)
    b = QPushButton("Aufnahmen-Ordner öffnen")
    b.clicked.connect(ctl._open_recordings)
    row.addWidget(b)
    gl.addLayout(row)
    ctl.rec_label = _hint("")
    gl.addWidget(ctl.rec_label)
    lay.addWidget(g)

    # Programm
    g = QGroupBox("Programm")
    gl = QVBoxLayout(g)
    row = QHBoxLayout()
    ctl.update_btn = QPushButton("Nach Update suchen")
    ctl.update_btn.clicked.connect(ctl._update_clicked)
    row.addWidget(ctl.update_btn, 1)
    lb = QPushButton("Logo-Ordner öffnen")
    lb.clicked.connect(ctl._open_logos)
    row.addWidget(lb)
    gl.addLayout(row)
    ctl.auto_update_cb = QCheckBox("Beim Start automatisch nach Updates suchen")
    ctl.auto_update_cb.setChecked(bool(ctl.cfg.get("update_auto", True)))
    ctl.auto_update_cb.toggled.connect(ctl._set_auto_update)
    gl.addWidget(ctl.auto_update_cb)
    ctl.autostart_cb = QCheckBox(
        "Mit Windows starten (wartet unsichtbar auf dein Spiel, Symbol neben der Uhr)"
    )
    ctl.autostart_cb.setChecked(system.autostart_enabled())
    ctl.autostart_cb.setEnabled(system.autostart_possible())
    if not system.autostart_possible():
        ctl.autostart_cb.setToolTip("Geht nur mit der Boxenfunk.exe unter Windows.")
    ctl.autostart_cb.toggled.connect(ctl._set_autostart)
    gl.addWidget(ctl.autostart_cb)
    row = QHBoxLayout()
    b = QPushButton("Widget-Positionen zurücksetzen")
    b.setToolTip(
        "Stellt alle Widgets der gerade aktiven Voreinstellung wieder an ihren Startplatz und auf "
        "normale Größe, z. B. wenn du eins nicht mehr findest."
    )
    b.clicked.connect(ctl.reset_positions)
    row.addWidget(b, 1)
    b = QPushButton("Fehlerprotokoll öffnen")
    b.setToolTip("Öffnet den Ordner mit boxenfunk.log. Die Datei hilft bei der Fehlersuche.")
    b.clicked.connect(ctl._open_log)
    row.addWidget(b)
    gl.addLayout(row)
    gl.addWidget(
        _hint(
            "Im Logo-Ordner liegen deine Herstellerlogos, eine Datei pro Marke (z. B. porsche.png)."
        )
    )
    lay.addWidget(g)

    # Tasten
    g = QGroupBox("Tasten (auch im Spiel)")
    gl = QGridLayout(g)
    for i, (key, text_) in enumerate(
        (("overlays", "Overlays ein/aus"), ("verschieben", "Overlay verschieben"))
    ):
        gl.addWidget(_lab(text_), i, 0)
        gl.addWidget(_lab(f"<b>{system.HOTKEYS[key][0]}</b>"), i, 1)
    ctl.hotkey_label = _hint("")
    gl.addWidget(ctl.hotkey_label, 2, 0, 1, 2)
    lay.addWidget(g)
    lay.addStretch(1)
    return page


# -- Einstellungen je Widget („Bearbeiten“) --


def _build_dialogs(ctl: Controller, parent: QWidget) -> None:
    """Je Widget ein Einstellfenster (overlay/einstellungen.py), Reiter aus ``OPTIONS``."""
    from boxenfunk.overlay.einstellungen import build_dialog

    ctl.widget_dialogs = {}
    ctl.anim_boxes = {}
    for o in ctl.overlays:
        anim = _anim_tab(ctl, o.key) if o.key in ("standings", "relative") else None
        ctl.widget_dialogs[o.key] = build_dialog(ctl, o, parent, anim)


def _anim_tab(ctl: Controller, key: str) -> QWidget:
    from boxenfunk.overlay.controller import ANIM_WIDGETS

    page = QWidget()
    lay = QVBoxLayout(page)
    lay.addWidget(
        _hint(
            "Wie die Zeilen ihre Plätze tauschen, wenn jemand überholt. Die Vorschau zeigt die "
            "Auswahl sofort."
        )
    )
    grp = QGroupBox(ANIM_WIDGETS[key])
    g = QVBoxLayout(grp)
    row = QHBoxLayout()
    row.addWidget(_lab("Art"))
    kind = QComboBox()
    for k, name in ANIM_KINDS:
        kind.addItem(name, k)
    row.addWidget(kind, 1)
    row.addWidget(_lab("Tempo"))
    tempo = QComboBox()
    for k, name in ANIM_TEMPOS:
        tempo.addItem(name, k)
    row.addWidget(tempo)
    g.addLayout(row)
    preview = AnimPreview(key)
    g.addWidget(preview)
    lay.addWidget(grp)
    a = ctl._anim_cfg(key)
    kind.setCurrentIndex(max(0, kind.findData(a["art"])))
    tempo.setCurrentIndex(max(0, tempo.findData(a["tempo"])))
    preview.configure(a["art"], a["tempo"])
    kind.currentIndexChanged.connect(lambda _i, k=key: ctl._set_anim(k))
    tempo.currentIndexChanged.connect(lambda _i, k=key: ctl._set_anim(k))
    ctl.anim_boxes[key] = (kind, tempo, preview)
    lay.addStretch(1)
    return page
