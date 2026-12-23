"""Grundgerüst für ein Overlay-Fenster: durchsichtig, rahmenlos, immer im Vordergrund.

Im Rennen klickt man durch die Fenster hindurch (``locked``). Im Verschiebe-Modus bekommen
sie einen gestrichelten Rahmen und lassen sich mit der Maus ziehen.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontDatabase,
    QLinearGradient,
    QPainter,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import QWidget

from boxenfunk.core.tracker import SessionTracker
from boxenfunk.model.race_state import RaceState
from boxenfunk.overlay import options
from boxenfunk.overlay.anim import Draw, RowAnimator

log = logging.getLogger(__name__)

FONT_DIR = Path(__file__).with_name("fonts")
# Schriften je Style (alle OFL-Lizenz, siehe fonts/OFL.txt): Stamm -> Dateien
FONT_FILES = {
    "Exo2": ("Exo2.ttf", "Exo2-Italic.ttf"),
    "Roboto": ("Roboto-400.ttf", "Roboto-500.ttf", "Roboto-700.ttf", "Roboto-900.ttf"),
    "Inter": ("Inter-400.ttf", "Inter-600.ttf", "Inter-700.ttf", "Inter-800.ttf"),
    # Weitere Schriften aus den Entwürfen (Standings-Muster: Exo 2, Rajdhani, Titillium, Barlow Cond.)
    "Rajdhani": (
        "Rajdhani-Regular.ttf",
        "Rajdhani-Medium.ttf",
        "Rajdhani-SemiBold.ttf",
        "Rajdhani-Bold.ttf",
    ),
    "Titillium": (
        "TitilliumWeb-Regular.ttf",
        "TitilliumWeb-SemiBold.ttf",
        "TitilliumWeb-SemiBoldItalic.ttf",
        "TitilliumWeb-Bold.ttf",
        "TitilliumWeb-Black.ttf",
    ),
    "Barlow": (
        "BarlowCondensed-Regular.ttf",
        "BarlowCondensed-Medium.ttf",
        "BarlowCondensed-SemiBold.ttf",
        "BarlowCondensed-SemiBoldItalic.ttf",
        "BarlowCondensed-Bold.ttf",
        "BarlowCondensed-ExtraBold.ttf",
    ),
}
_TNUM = QFont.Tag("tnum")
_families: dict[str, str] = {}
_font_style = "Exo2"
_font_override: str | None = None  # Schrift eines einzelnen Widgets, nur während es zeichnet
_font_narrow = False  # „Schmal“: Buchstaben enger zusammen (wie im Entwurf: -0,02 em)


def _load_family(stem: str) -> str:
    if stem not in _families:
        fams: list[str] = []
        for f in FONT_FILES.get(stem, ()):
            fid = QFontDatabase.addApplicationFont(str(FONT_DIR / f))
            if fid >= 0:
                fams += QFontDatabase.applicationFontFamilies(fid)
        _families[stem] = fams[0] if fams else "Segoe UI"
    return _families[stem]


def set_font_style(stem: str) -> None:
    """Schrift des aktiven Styles (overlay/style.py)."""
    global _font_style
    _font_style = stem if stem in FONT_FILES else "Exo2"


def font_family() -> str:
    """Schrift des aktiven Styles (Standard Exo 2 aus dem Design), sonst Segoe UI.

    Hat das Widget, das gerade zeichnet, eine eigene Schrift gewählt, gilt diese."""
    return _load_family(_font_override or _font_style)


def set_font_override(stem: str | None, narrow: bool = False) -> tuple[str | None, bool]:
    """Eigene Schrift eines Widgets setzen (None = Style), dazu „Schmal“.

    Gibt die vorigen Werte zurück (zum Zurücksetzen mit ``set_font_override(*prev)``)."""
    global _font_override, _font_narrow
    prev = (_font_override, _font_narrow)
    _font_override = stem if stem in FONT_FILES else None
    _font_narrow = bool(narrow)
    return prev


def ov_font(px: float, weight: int = 600, italic: bool = False, digits: bool = True) -> QFont:
    """Schrift des Styles. ``digits``: Ziffern gleich breit, damit Zahlen nicht zittern.

    Für Namen aus, sonst rückt z. B. Inter den Bindestrich in „Jean-Baptiste“ auseinander."""
    f = QFont(font_family())
    f.setPixelSize(max(6, round(px)))
    f.setWeight(QFont.Weight(weight))
    f.setItalic(italic)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    if digits:
        f.setFeature(_TNUM, 1)
    if _font_narrow:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, -0.02 * f.pixelSize())
    return f


# Farben aus dem Design (docs/design, Standings-Muster)
WHITE = QColor("#ffffff")
DIM = QColor("#9aa3b0")
GAIN = QColor("#52e05a")
LOSS = QColor("#ff7a62")
PB = QColor("#1fbf4a")
OB = QColor("#b23cff")
ME = QColor("#1e8b96")
ME_BAR = QColor("#38c6d4")
YELLOW = QColor("#f5c518")
ORANGE = QColor("#ff9f1c")
RED = QColor("#ff4040")
BLUE = QColor("#5aa9ff")
VE_BLUE = QColor("#3d8bfd")
HDR_BG = QColor(26, 30, 38, 225)
ROW_A = QColor(22, 30, 42, 215)
ROW_B = QColor(30, 38, 52, 215)
ME_BG = QColor(26, 110, 120, 235)
# Weitere Rollen, die der Style umfärbt (overlay/style.py)
GAP_BG = QColor(15, 20, 28, 200)  # Lücke zwischen Standings-Gruppen
PANEL_BG = QColor(20, 27, 38, 225)  # Hintergrund der Kasten-Widgets
FC_BG = QColor(14, 16, 20, 232)  # Hintergrund Sprit-Rechner
REL_ME_BG = QColor(200, 162, 74, 235)  # eigene Zeile im Relative
REL_ME_BAR = QColor("#f5c518")
LAP_UP = QColor("#ff7a62")  # Relative: Auto liegt Runden vor mir
LAP_DOWN = QColor("#7db7ff")  # Relative: Auto liegt Runden hinter mir
NUM = QColor("#ffffff")  # Startnummer
STINT = QColor("#ffffff")  # Stint-Runden in den Standings
TRACK = QColor(255, 255, 255, 30)  # leerer Teil von Balken und Ringen
LINE = QColor(255, 255, 255, 30)  # Trennlinien
CHIP = QColor(255, 255, 255, 28)  # kleine Kästchen im Text
SOFT = QColor(255, 255, 255, 190)  # Beschriftungen, die gut lesbar bleiben sollen
EDGE = QColor(255, 255, 255, 0)  # feiner Rand um jedes Widget
ACCENT = QColor("#f5c518")  # Hervorhebung: knapper Wert, eigenes Auto
WINDOW = QColor("#3ddc54")  # Boxenfenster in der Strategie
THROTTLE = QColor("#3ddc54")
BRAKE = QColor("#ff4040")

TYRE_COLORS = {
    "soft": QColor("#ff4040"),
    "medium": QColor("#f5c518"),
    "hard": QColor("#ffffff"),
    "wet": QColor("#3d8bfd"),
    "inter": QColor("#3ddc84"),
}


# Fahrerfarben (Strategie), der Style tauscht den Inhalt aus
DRIVERS = [QColor(c) for c in ("#4fc3f7", "#ffb21e", "#b388ff", "#7bd88f")]


class Form:
    """Formen des aktiven Styles (overlay/style.py), von den Zeichenhilfen unten gelesen."""

    radius = 6.0  # Ecken der Kästen
    block = 4.0  # Ecken von Kopfzeile und Zeilenblöcken
    chip = 3.0  # Ecken kleiner Kästchen
    sheen = 0.0  # Lichtverlauf von oben: 0 = einfarbig, 0.1 = oben 10 % heller
    round_bars = False


def fmt_lap(t: float | None) -> str:
    if t is None or t <= 0:
        return "-"
    m, s = divmod(t, 60)
    return f"{int(m)}:{s:06.3f}" if m else f"{s:.3f}"


def fmt_lap_short(t: float | None) -> str:
    if t is None or t <= 0:
        return "-"
    m, s = divmod(t, 60)
    return f"{int(m)}:{s:04.1f}" if m else f"{s:.1f}"


def fmt_clock(t: float | None) -> str:
    if t is None:
        return "-"
    t = max(0, int(t))
    h, r = divmod(t, 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"


def fmt_gap(t: float | None) -> str:
    if t is None:
        return ""
    if abs(t) >= 100:
        return f"{t:.0f}"
    return f"{t:.1f}"


class Overlay(QWidget):
    """Basisklasse. Unterklassen implementieren ``paint_overlay`` und ``preferred_size``."""

    moved = Signal()
    key = "overlay"
    fast = False  # True = bekommt die schnellen Eingabe-Daten (60-mal pro Sekunde)
    default_on = True  # neue Widgets: False = erst an, wenn du sie im Startfenster einschaltest
    title = "Overlay"
    OPTIONS: tuple[options.Opt, ...] = options.common_look()  # Einstellungen („Bearbeiten“)

    def __init__(self, scale: float = 1.0) -> None:
        super().__init__(None)
        self.scale = scale
        self.opts: dict = options.defaults(self.OPTIONS)
        self.state: RaceState | None = None
        self.tracker: SessionTracker | None = None
        self._locked = True
        self._paint_error = ""  # letzter gemeldeter Zeichenfehler
        self._drag_from: QPoint | None = None
        self._resize_from: tuple[QPoint, float, int] | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle(f"Boxenfunk – {self.title}")
        self._apply_flags()
        # Animationen (Positionswechsel): solange etwas läuft, 60-mal pro Sekunde neu zeichnen
        self.anim: RowAnimator | None = None
        self._anim_timer = QTimer(self)
        self._anim_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._anim_step)

    def _anim_step(self) -> None:
        if self.anim is None or not self.anim.active(time.monotonic()):
            self._anim_timer.stop()
        self.update()

    def _anim_draws(self, keys, positions) -> list[Draw]:
        """Wo jede Zeile gerade zu sehen ist (ohne Animation: an ihrem Platz)."""
        if self.anim is None:
            return [Draw(k, i) for i, k in enumerate(keys)]
        return self.anim.frame(keys, time.monotonic(), positions)

    def _anim_kick(self) -> None:
        if (
            self.anim is not None
            and not self._anim_timer.isActive()
            and self.anim.active(time.monotonic())
        ):
            self._anim_timer.start()

    # -- Einstellungen je Widget --

    def opt(self, key: str):
        return self.opts.get(key)

    def set_opts(self, vals: dict) -> None:
        """Neue Einstellungen übernehmen und sofort neu zeichnen."""
        self.opts = dict(vals)
        self.apply_opts()
        if self.state is not None and self.tracker is not None:
            self.on_data()
        self.relayout()
        self.update()

    def apply_opts(self) -> None:
        """Für Widgets, die Einstellungen in eigene Werte umrechnen."""

    def bg(self, color: QColor, bright: str = "helligkeit") -> QColor:
        """Hintergrundfarbe mit Deckkraft und Helligkeit dieses Widgets."""
        c = QColor(color)
        k = self.opts.get(bright, 100) if bright else 100
        if k and k != 100:
            h, s, v, a = c.getHsv()
            v = int(min(255, max(0, (v if v > 0 else 1) * k / 100)))
            c = QColor.fromHsv(max(0, h), s, v, a)
        op = self.opts.get("deckkraft", 100)
        if op != 100:
            c.setAlpha(int(c.alpha() * op / 100))
        return c

    def col(self, key: str, fallback: QColor) -> QColor:
        """Eigene Farbe aus den Einstellungen, sonst die Farbe des Styles."""
        v = self.opts.get(key)
        return QColor(v) if v else fallback

    # -- Fenster-Verhalten --

    def _apply_flags(self) -> None:
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.NoDropShadowWindowHint
        )
        if self._locked:
            flags |= (
                Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus
            )
        visible = self.isVisible()
        self.setWindowFlags(flags)
        if visible:
            self.show()

    def set_locked(self, locked: bool) -> None:
        if locked != self._locked:
            self._locked = locked
            self._apply_flags()
            self.update()

    @property
    def locked(self) -> bool:
        return self._locked

    def set_scale(self, scale: float) -> None:
        self.scale = scale
        self.relayout()

    # Strecken: Breite/Höhe als Faktor zur natürlichen Größe. Widgets zeichnen in die echte
    # Fenstergröße und blenden Teile aus, wenn der Platz nicht reicht.
    needs_driver = False  # nur sinnvoll, wenn du selbst fährst
    can_stretch_w = True
    can_stretch_h = True
    stretch_w = 1.0
    stretch_h = 1.0

    def min_size(self) -> tuple[float, float]:
        """Kleinste sinnvolle Größe (Pixel). Kleiner lässt sich das Widget nicht ziehen."""
        w, h = self.preferred_size()
        return w * 0.6, h * 0.6

    def set_stretch(self, sw: float, sh: float) -> None:
        self.stretch_w = sw if self.can_stretch_w else 1.0
        self.stretch_h = sh if self.can_stretch_h else 1.0
        self.relayout()

    def relayout(self) -> None:
        w, h = self.preferred_size()
        mw, mh = self.min_size()
        w = max(mw, w * self.stretch_w)
        h = max(mh, h * self.stretch_h)
        if (int(w), int(h)) != (self.width(), self.height()):
            self.setFixedSize(max(10, int(w)), max(10, int(h)))

    # Ecke unten rechts: alles gleichmäßig größer/kleiner. Ränder: nur breiter/höher.
    HANDLE = 18
    EDGE = 8
    MIN_SCALE, MAX_SCALE = 0.4, 3.0

    def _in_handle(self, pos) -> bool:
        return pos.x() >= self.width() - self.HANDLE and pos.y() >= self.height() - self.HANDLE

    def _edge_at(self, pos) -> str:
        """Welcher Rand unter der Maus liegt: Buchstaben aus "lrtb" (leer = keiner)."""
        e = ""
        if self.can_stretch_w:
            if pos.x() <= self.EDGE:
                e += "l"
            elif pos.x() >= self.width() - self.EDGE:
                e += "r"
        if self.can_stretch_h:
            if pos.y() <= self.EDGE:
                e += "t"
            elif pos.y() >= self.height() - self.EDGE:
                e += "b"
        return e

    def mousePressEvent(self, e) -> None:  # noqa: N802 (Qt-Name)
        if self._locked or e.button() != Qt.MouseButton.LeftButton:
            return
        g = e.globalPosition().toPoint()
        pos = e.position().toPoint()
        if self._in_handle(pos):
            self._resize_from = (g, self.scale, max(1, self.width()))
        elif edge := self._edge_at(pos):
            self._stretch_from = (g, edge, self.geometry(), *self.preferred_size())
        else:
            self._drag_from = g - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        g = e.globalPosition().toPoint()
        if self._resize_from is not None:
            start, s0, w0 = self._resize_from
            new_w = max(20, w0 + (g.x() - start.x()))
            scale = min(self.MAX_SCALE, max(self.MIN_SCALE, s0 * new_w / w0))
            self.set_scale(round(scale, 3))
            self.update()
        elif getattr(self, "_stretch_from", None) is not None:
            start, edge, geo, nw, nh = self._stretch_from
            dx, dy = g.x() - start.x(), g.y() - start.y()
            mw, mh = self.min_size()
            x, y, w, h = geo.x(), geo.y(), geo.width(), geo.height()
            if "r" in edge:
                w = max(mw, geo.width() + dx)
            if "l" in edge:
                w = max(mw, geo.width() - dx)
                x = geo.x() + geo.width() - w
            if "b" in edge:
                h = max(mh, geo.height() + dy)
            if "t" in edge:
                h = max(mh, geo.height() - dy)
                y = geo.y() + geo.height() - h
            self.set_stretch(w / nw if nw else 1.0, h / nh if nh else 1.0)
            self.move(int(x), int(y))
            self.update()
        elif self._drag_from is not None:
            self.move(g - self._drag_from)
        elif not self._locked:
            pos = e.position().toPoint()
            edge = self._edge_at(pos)
            if self._in_handle(pos):
                cur = Qt.CursorShape.SizeFDiagCursor
            elif edge in ("l", "r"):
                cur = Qt.CursorShape.SizeHorCursor
            elif edge in ("t", "b"):
                cur = Qt.CursorShape.SizeVerCursor
            elif edge in ("lt", "rb"):
                cur = Qt.CursorShape.SizeFDiagCursor
            elif edge:
                cur = Qt.CursorShape.SizeBDiagCursor
            else:
                cur = Qt.CursorShape.SizeAllCursor
            self.setCursor(cur)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if (
            self._drag_from is not None
            or self._resize_from is not None
            or getattr(self, "_stretch_from", None) is not None
        ):
            self._drag_from = None
            self._resize_from = None
            self._stretch_from = None
            self.moved.emit()

    # -- Daten und Zeichnen --

    def set_data(self, state: RaceState | None, tracker: SessionTracker | None) -> None:
        self.state = state
        self.tracker = tracker
        self.on_data()
        self.relayout()
        self.update()

    def on_data(self) -> None:
        """Für Widgets, die Verläufe sammeln (z. B. Inputs)."""

    def preferred_size(self) -> tuple[float, float]:
        return 200 * self.scale, 100 * self.scale

    def paintEvent(self, _e) -> None:  # noqa: N802
        # p.end() muss immer laufen: ein offener Painter kann das ganze Programm beenden
        p = QPainter(self)
        try:
            self._paint(p)
            self._paint_error = ""
        except Exception as e:
            msg = f"{type(e).__name__}: {e}"
            if msg != self._paint_error:  # nicht 60-mal pro Sekunde dasselbe schreiben
                self._paint_error = msg
                log.exception("Widget „%s“ konnte nicht gezeichnet werden", self.title)
        finally:
            p.end()

    def _paint(self, p: QPainter) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        prev = set_font_override(self.opts.get("schrift"), bool(self.opts.get("schmal")))
        try:
            if self.state is not None and self.tracker is not None:
                p.save()
                try:
                    self.paint_overlay(p)
                finally:
                    p.restore()
                self._anim_kick()
            else:
                self.paint_placeholder(p)
        finally:
            set_font_override(*prev)
        if not self._locked:
            p.setPen(QPen(YELLOW, 2, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(self.rect()).adjusted(1, 1, -1, -1))
            # Griff zum Vergrößern/Verkleinern
            w, h, k = self.width(), self.height(), self.HANDLE
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(YELLOW)
            p.drawPolygon(QPolygonF([QPointF(w, h - k), QPointF(w, h), QPointF(w - k, h)]))
            p.setFont(ov_font(11 * self.scale))
            p.setPen(YELLOW)
            p.drawText(
                QRectF(self.rect()).adjusted(6, 2, -6 - self.HANDLE, -2),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
                self.title,
            )

    def paint_placeholder(self, p: QPainter) -> None:
        if self._locked:
            return
        panel(p, QRectF(self.rect()), HDR_BG, self.scale)
        p.setFont(ov_font(14 * self.scale))
        p.setPen(DIM)
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, f"{self.title}\n(wartet auf Daten)")

    def paint_overlay(self, p: QPainter) -> None:
        raise NotImplementedError


def text(
    p: QPainter,
    x: float,
    y: float,
    w: float,
    h: float,
    s: str,
    color: QColor,
    align: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft,
) -> None:
    p.setPen(color)
    p.drawText(QRectF(x, y, w, h), align | Qt.AlignmentFlag.AlignVCenter, s)


def ink_on(bg: QColor) -> QColor:
    """Schrift, die auf dieser Fläche lesbar ist (dunkel auf hell, weiß auf dunkel)."""
    lum = 0.299 * bg.red() + 0.587 * bg.green() + 0.114 * bg.blue()
    return QColor("#111111") if lum > 140 else QColor(WHITE)


def _lit(color: QColor, k: float) -> QColor:
    """Farbe um den Anteil k Richtung Weiß, Deckkraft bleibt."""
    return QColor(
        round(color.red() + (255 - color.red()) * k),
        round(color.green() + (255 - color.green()) * k),
        round(color.blue() + (255 - color.blue()) * k),
        color.alpha(),
    )


def panel(p: QPainter, r: QRectF, color: QColor, s: float, radius: float | None = None) -> None:
    """Hintergrund eines Widgets oder einer Kopfzeile in der Form des Styles."""
    rad = (Form.radius if radius is None else radius) * s
    brush = QBrush(color)
    if Form.sheen:
        g = QLinearGradient(0, r.top(), 0, r.bottom())
        g.setColorAt(0.0, _lit(color, Form.sheen))
        g.setColorAt(min(1.0, 48 * s / max(1.0, r.height())), color)
        brush = QBrush(g)
    p.setBrush(brush)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(r, rad, rad)
    if EDGE.alpha():
        p.setPen(QPen(EDGE, max(1.0, s)))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), rad, rad)
        p.setPen(Qt.PenStyle.NoPen)


def bar(p: QPainter, r: QRectF, frac: float, color: QColor, track: bool = True) -> None:
    """Füllstand-Balken (0 bis 1), im Style mit runden Enden."""
    rad = min(r.width(), r.height()) / 2 if Form.round_bars else 0.0
    p.setPen(Qt.PenStyle.NoPen)
    if track:
        p.setBrush(TRACK)
        p.drawRoundedRect(r, rad, rad)
    fw = r.width() * max(0.0, min(1.0, frac))
    if fw <= 0:
        return
    p.save()
    p.setClipRect(QRectF(r.x(), r.y(), fw, r.height()), Qt.ClipOperation.IntersectClip)
    p.setBrush(color)
    p.drawRoundedRect(r, rad, rad)
    p.restore()


def chip(p: QPainter, r: QRectF, color: QColor, s: float) -> None:
    """Kleines Kästchen hinter einem Text."""
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    p.drawRoundedRect(r, Form.chip * s, Form.chip * s)


def wash(p: QPainter, r: QRectF, color: QColor, strength: float) -> None:
    """Farbe, die von links nach rechts ausläuft (Klassenfarbe in den Zeilen)."""
    if strength <= 0:
        return
    g = QLinearGradient(r.left(), 0, r.right(), 0)
    for at, k in ((0.0, 1.0), (0.35, 0.45), (1.0, 0.0)):
        c = QColor(color)
        c.setAlphaF(min(1.0, strength * k))
        g.setColorAt(at, c)
    p.fillRect(r, QBrush(g))


RIGHT = Qt.AlignmentFlag.AlignRight
CENTER = Qt.AlignmentFlag.AlignHCenter
LEFT = Qt.AlignmentFlag.AlignLeft
