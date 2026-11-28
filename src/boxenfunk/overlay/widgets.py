"""Die ersten fünf Overlays (Prototyp): Standings, Relative, Delta, Inputs, VE & Sprit.

Aussehen nach den Mustern aus dem Design-Thread (Schrift Exo 2, dunkle Zeilen, eigene Zeile
türkis). Einstellungsfenster je Widget kommen später (T3/T4); hier gelten feste Werte.
"""

from __future__ import annotations

from collections import deque
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtSvg import QSvgRenderer

from boxenfunk.core.flags import Flag, FlagState
from boxenfunk.core.heatmap import COMPOUND_COLOR, COMPOUND_SYMBOL, brake_color, tyre_color
from boxenfunk.core.views import energy_view, fuel_calc_view, standings_blocks
from boxenfunk.model.race_state import CarState, PitState, SessionKind
from boxenfunk.overlay import style
from boxenfunk.overlay.anim import RowAnimator, y_at
from boxenfunk.overlay.base import (
    BRAKE,
    CENTER,
    DIM,
    FC_BG,
    GAIN,
    GAP_BG,
    HDR_BG,
    LAP_DOWN,
    LAP_UP,
    LOSS,
    ME_BAR,
    ME_BG,
    NUM,
    OB,
    ORANGE,
    PANEL_BG,
    PB,
    RED,
    REL_ME_BAR,
    REL_ME_BG,
    RIGHT,
    ROW_A,
    ROW_B,
    STINT,
    THROTTLE,
    TYRE_COLORS,
    VE_BLUE,
    WHITE,
    YELLOW,
    Overlay,
    fmt_clock,
    fmt_lap,
    fmt_lap_short,
    ov_font,
    text,
)
from boxenfunk.overlay.style import class_color

# --- Herstellerlogos ---------------------------------------------------------


class Logos:
    """Lädt Logos (``<marke>.svg`` oder ``.png``, weiß) aus einem Ordner, sonst Kürzel."""

    def __init__(self, folder: Path | None) -> None:
        self.folder = folder
        self._cache: dict[tuple[str, int], QPixmap | None] = {}

    def get(self, brand: str, size: int) -> QPixmap | None:
        key = (brand, size)
        if key in self._cache:
            return self._cache[key]
        pm = None
        if self.folder and brand:
            for ext in ("svg", "png"):
                f = self.folder / f"{brand}.{ext}"
                if f.exists():
                    pm = self._load(f, size)
                    break
        self._cache[key] = pm
        return pm

    @staticmethod
    def _load(f: Path, size: int) -> QPixmap | None:
        if f.suffix == ".svg":
            r = QSvgRenderer(str(f))
            if not r.isValid():
                return None
            pm = QPixmap(size, size)
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            vb = r.viewBoxF()
            if vb.width() > 0 and vb.height() > 0:
                k = min(size / vb.width(), size / vb.height())
                w, h = vb.width() * k, vb.height() * k
                r.render(p, QRectF((size - w) / 2, (size - h) / 2, w, h))
            else:
                r.render(p)
            p.end()
            return pm
        pm = QPixmap(str(f))
        if pm.isNull():
            return None
        return pm.scaled(
            size,
            size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )


def draw_logo(
    p: QPainter, logos: Logos, car: CarState, x: float, y: float, w: float, h: float
) -> None:
    size = int(min(w, h) * 0.8)
    pm = logos.get(car.brand, size)
    if pm is not None:
        p.drawPixmap(int(x + (w - pm.width()) / 2), int(y + (h - pm.height()) / 2), pm)
        return
    ab = (car.brand[:3] or "?").upper()
    p.save()
    p.setFont(ov_font(h * 0.36, 700))
    text(p, x, y, w, h, ab, DIM, CENTER)
    p.restore()


def paint_glow(p: QPainter, r: QRectF, glow: float) -> None:
    """Aufleuchten nach Positionswechsel: grün = gewonnen, rot = verloren."""
    if not glow:
        return
    col = QColor(GAIN if glow > 0 else LOSS)
    col.setAlpha(int(120 * min(1.0, abs(glow))))
    p.fillRect(r, col)
    col.setAlpha(int(255 * min(1.0, abs(glow))))
    p.fillRect(QRectF(r.x(), r.y(), r.width() * 0.012 + 3, r.height()), col)


def paint_me_marker(p: QPainter, r: QRectF, s: float, bar: QColor) -> None:
    """Kennzeichen der eigenen Zeile: Balken links, im Style design_1 dünner Rahmen."""
    edge = style.me_outline()
    if edge is None:
        p.fillRect(QRectF(r.x(), r.y(), 5 * s, r.height()), bar)
        return
    p.save()
    p.setPen(QPen(edge, max(1.0, 1.2 * s)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(r.adjusted(0.5, 0.5, -0.5, -0.5))
    p.restore()


def tyre_dot(p: QPainter, compound: str, cx: float, cy: float, r: float) -> None:
    col = TYRE_COLORS.get(compound.lower()[:6].rstrip(), None)
    if col is None:
        for k, v in TYRE_COLORS.items():
            if compound.lower().startswith(k):
                col = v
                break
    p.setPen(QPen(col or DIM, max(1.5, r * 0.32)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(cx, cy), r, r)


def session_letter(kind: SessionKind) -> str:
    return {"training": "T", "quali": "Q", "warmup": "W", "rennen": "R"}.get(kind.value, "?")


# --- Standings ----------------------------------------------------------------


def short_name(name: str) -> str:
    """Vorname als Anfangsbuchstabe mit Punkt: "Max Mustermann" → "M. Mustermann".

    Wie TinyPedal (``formatter.shorten_driver_name``), nur mit Leerzeichen nach dem Punkt.
    """
    parts = name.split()
    if len(parts) < 2:
        return name.strip()
    return f"{parts[0][:1]}. {parts[-1]}"


def fit_name(name: str, max_w: float, fm: QFontMetricsF, mode: str) -> tuple[str, bool]:
    """Namen für eine Spaltenbreite wählen. Gibt (Text, läuft über) zurück.

    mode "kuerzen": passt der volle Name nicht, wird der Vorname zum Anfangsbuchstaben.
    mode "ausblenden": immer der volle Name. Was nicht passt, läuft weich aus (Fade).
    """
    if fm.horizontalAdvance(name) <= max_w:
        return name, False
    if mode == "kuerzen":
        short = short_name(name)
        return short, fm.horizontalAdvance(short) > max_w
    return name, True


def draw_fading_text(
    p: QPainter, x: float, y: float, w: float, h: float, s: str, col: QColor, fade: float
) -> None:
    """Text links ausgerichtet, der am rechten Rand der Spalte weich unsichtbar wird."""
    g = QLinearGradient(x + w - fade, 0, x + w, 0)
    g.setColorAt(0.0, col)
    end = QColor(col)
    end.setAlpha(0)
    g.setColorAt(1.0, end)
    p.save()
    p.setClipRect(QRectF(x, y, w, h), Qt.ClipOperation.IntersectClip)
    p.setPen(QPen(QBrush(g), 1))
    p.drawText(
        QRectF(x, y, w * 3, h), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, s
    )
    p.restore()


def _demo_blocks() -> list:
    """Beispielzeilen, damit man die Spalten auch ohne laufendes Spiel einstellen kann."""
    from boxenfunk.core.views import StandingsRow

    cars = [
        ("Lena Hoffmann", "7", "ferrari", 1, None, 0, "", [0.3, -0.2, 0.1]),
        ("Jean-Baptiste Delacroix-Moreau", "51", "porsche", 2, "1.8", 1, "ob", [0.4, 0.2, -0.1]),
        ("Du", "397", "porsche", 3, "4.2", -1, "pb", [None, 0.0, 0.0]),
        ("Sofia Rinaldi", "88", "bmw", 4, "9.6", 0, "", [-0.5, -0.3, 0.2]),
        ("Tom Berger", "12", "lexus", 5, "+1L", 2, "", [0.1, 0.6, 0.0]),
    ]
    rows = []
    prev_gap = 0.0
    for name, num, brand, pos, gap, gained, kind, trend in cars:
        c = CarState(
            car_id=num,
            driver=name,
            number=num,
            team="",
            model="",
            brand=brand,
            car_class="GT3",
            position=pos,
            class_position=pos,
            laps=20,
            last_lap=113.4 + pos * 0.3,
            energy=0.85 - pos * 0.12,
            tyre_compound="Medium",
            is_player=name == "Du",
            pit_stops=1,
        )
        try:
            g = float(gap) if gap else 0.0
        except ValueError:
            g = prev_gap
        interval = "" if gap is None else (gap if gap.startswith("+") else f"{g - prev_gap:.1f}")
        prev_gap = g
        rows.append(StandingsRow(c, gap or "", interval, gained or None, kind, 8, trend))
    return [("GT3", rows)]


class StandingsOverlay(Overlay):
    key = "standings"
    title = "Standings"

    # Spalten: (Name, Breite in Schrift-Einheiten)
    COLS = (
        ("pos", 2.2),
        ("gain", 2.7),
        ("num", 2.6),
        ("name", 9.0),
        ("logo", 2.0),
        ("gap", 3.3),
        ("int", 3.3),
        ("last", 4.4),
        ("tyre", 1.6),
        ("ve", 4.0),
        ("pit", 3.7),
        ("stops", 1.4),
        ("t1", 2.6),
        ("t2", 2.6),
        ("t3", 2.6),
    )
    DEFAULT_W = dict(COLS)
    # Kurze Namen der Spalten, im Spalten-Bearbeitungsmodus über den Spalten
    LABELS = {
        "pos": "Pos",
        "gain": "+/-",
        "num": "Nr",
        "name": "Name",
        "logo": "Marke",
        "gap": "Abst.",
        "int": "Int.",
        "last": "Letzte",
        "tyre": "Reifen",
        "ve": "VE",
        "pit": "Stint",
        "stops": "Stopps",
        "t1": "T1",
        "t2": "T2",
        "t3": "T3",
    }
    # Mindestbreite: der breiteste übliche Inhalt muss noch ganz hineinpassen.
    # (Beispieltext, Schriftgröße relativ, Zuschlag in Schrift-Einheiten)
    MIN_CONTENT = {
        "pos": ("88", 1.0, 0.55),
        "gain": ("8", 1.0, 1.55),
        "num": ("888", 1.0, 0.5),
        "logo": ("", 1.0, 1.4),
        "gap": ("+88L", 1.0, 0.45),
        "int": ("+88L", 1.0, 0.45),
        "last": ("8:88.8", 1.0, 0.5),
        "tyre": ("", 1.0, 1.0),
        "ve": ("100%", 0.95, 0.85),
        "pit": ("GARAGE", 0.75, 0.3),
        "stops": ("88", 1.0, 0.45),
        "t1": ("8.8", 1.0, 0.45),
        "t2": ("8.8", 1.0, 0.45),
        "t3": ("8.8", 1.0, 0.45),
    }
    NAME_MIN, NAME_MAX = 4.0, 30.0
    GRAB = 5  # so nah (Pixel) muss die Maus an einer gestrichelten Linie sein

    def __init__(self, scale: float = 1.0, logos: Logos | None = None) -> None:
        self.logos = logos or Logos(None)
        self._rows = 0
        self.only_my_class = False  # Einstellung „Standings: nur meine Klasse“
        self.col_widths: dict[str, float] = {}  # eigene Breiten (Schrift-Einheiten)
        self.name_mode = "kuerzen"  # oder "ausblenden"
        self.col_edit = False  # Spalten-Bearbeitungsmodus (Bleistift)
        self._col_drag: tuple[str, float, float] | None = None  # Spalte, Maus-x, Breite
        self._col_hover: str | None = None
        super().__init__(scale)
        self.anim = RowAnimator()

    # -- Spaltenbreiten --

    def col_limits(self, name: str) -> tuple[float, float]:
        """(kleinste, größte) Breite einer Spalte in Schrift-Einheiten."""
        if name == "name":
            return self.NAME_MIN, self.NAME_MAX
        sample, rel, extra = self.MIN_CONTENT[name]
        fm = QFontMetricsF(ov_font(100 * rel))
        lo = fm.horizontalAdvance(sample) / 100 * rel + extra if sample else extra
        lo = round(lo, 2)
        return lo, max(lo + 2.0, self.DEFAULT_W[name] * 2.5)

    def col_width(self, name: str) -> float:
        lo, hi = self.col_limits(name)
        return min(hi, max(lo, self.col_widths.get(name, self.DEFAULT_W[name])))

    def set_col_width(self, name: str, units: float) -> None:
        lo, hi = self.col_limits(name)
        units = round(min(hi, max(lo, units)), 2)
        if abs(units - self.DEFAULT_W[name]) < 0.01:
            self.col_widths.pop(name, None)
        else:
            self.col_widths[name] = units
        self.relayout()
        self.update()

    def reset_columns(self) -> None:
        self.col_widths = {}
        self.relayout()
        self.update()

    def set_col_edit(self, on: bool) -> None:
        if on == self.col_edit:
            return
        if on:
            # Breiter gezogenes Widget: den Zusatzplatz fest der Namen-Spalte geben, damit
            # jede Spalte genau so breit ist, wie sie gezeichnet wird.
            extra = self.width() - self.preferred_size()[0]
            if extra > 1:
                self.set_col_width("name", self.col_width("name") + extra / self.fs)
            self.stretch_w = 1.0
        self.col_edit = on
        self._col_drag = None
        self._col_hover = None
        self.relayout()
        self.update()

    def set_locked(self, locked: bool) -> None:
        if locked:
            self.set_col_edit(False)
        super().set_locked(locked)
        self.on_data()
        self.relayout()

    def _boundaries(self) -> list[tuple[str, float]]:
        """Rechte Kante (x in Pixel) jeder sichtbaren Spalte."""
        out, x = [], 0.0
        for n, w in self._cols():
            x += w
            out.append((n, x))
        return out

    def _col_at(self, px: float) -> str | None:
        best = None
        for n, x in self._boundaries():
            d = abs(px - x)
            if d <= max(self.GRAB, self.GRAB * self.scale) and (best is None or d < best[1]):
                best = (n, d)
        return best[0] if best else None

    def _gutter(self) -> float:
        """Im Verschiebe-Modus Platz rechts neben den Spalten für den Bleistift."""
        return 0.0 if self.locked else 30 * self.scale

    def _pencil_rect(self) -> QRectF:
        k = 22 * self.scale
        return QRectF(self.width() - k - 4 * self.scale, 2 * self.scale, k, k)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if not self.locked and e.button() == Qt.MouseButton.LeftButton:
            pos = e.position()
            if self._pencil_rect().contains(pos):
                self.set_col_edit(not self.col_edit)
                self.moved.emit()
                return
            if self.col_edit:
                name = self._col_at(pos.x())
                if name is not None:
                    self._col_drag = (name, e.globalPosition().x(), self.col_width(name))
                    return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self._col_drag is not None:
            name, x0, w0 = self._col_drag
            self.set_col_width(name, w0 + (e.globalPosition().x() - x0) / self.fs)
            return
        if self.col_edit and not self.locked:
            pos = e.position()
            hover = self._col_at(pos.x())
            if hover != self._col_hover:
                self._col_hover = hover
                self.update()
            if hover is not None:
                self.setCursor(Qt.CursorShape.SplitHCursor)
                return
        if not self.locked and self._pencil_rect().contains(e.position()):
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if self._col_drag is not None:
            self._col_drag = None
            self.moved.emit()  # speichern
            self.update()
            return
        super().mouseReleaseEvent(e)

    def _edge_at(self, pos) -> str:
        # Im Spalten-Modus keine Breite an den Rändern ziehen (dort liegen die Spaltenlinien)
        return "" if self.col_edit else super()._edge_at(pos)

    @property
    def fs(self) -> float:
        return 15 * self.scale

    @property
    def rh(self) -> float:
        return 26 * self.scale

    def _cols(self) -> list[tuple[str, float]]:
        show_ve = self.state is None or any(c.energy is not None for c in self.state.cars[:1])
        # Trend-Spalten wachsen mit den gefahrenen Runden (1, 2, dann 3)
        n_trend = max(
            (len(r.trend) for _, rows in getattr(self, "_blocks", []) for r in rows), default=0
        )
        skip = {"t1", "t2", "t3"} - {f"t{k}" for k in range(1, n_trend + 1)}
        if not show_ve:
            skip.add("ve")
        return [(n, self.col_width(n) * self.fs) for n, _ in self.COLS if n not in skip]

    can_stretch_h = False  # Höhe ergibt sich aus den Zeilen

    def min_size(self) -> tuple[float, float]:
        w, h = self.preferred_size()
        return w * 0.85, h

    def on_data(self) -> None:
        if self.state is None or self.tracker is None:
            # Ohne Spiel im Verschiebe-Modus: Beispielzeilen zum Einstellen der Spalten
            self._blocks = [] if self.locked else _demo_blocks()
            return
        self._blocks = standings_blocks(
            self.state,
            self.tracker,
            around=3 if self.only_my_class else 2,
            only_my_class=self.only_my_class,
        )

    @property
    def label_h(self) -> float:
        """Höhe der Klassen-Beschriftung über jedem Block."""
        return 0.8 * self.rh

    def preferred_size(self) -> tuple[float, float]:
        width = sum(w for _, w in self._cols()) + 8 * self.scale + self._gutter()
        blocks = getattr(self, "_blocks", [])
        n = sum(len(r) for _, r in blocks)
        gaps = sum(1 for _, rows in blocks for r in rows if r.gap_before)
        height = (
            self.rh * 1.25
            + 6 * self.scale
            + n * self.rh
            + len(blocks) * (6 * self.scale + self.label_h)
            + gaps * 6 * self.scale
        )
        return width, max(height, self.rh * 3)

    def paint_overlay(self, p: QPainter) -> None:
        st = self.state
        me = st.player_car()
        parts = [session_letter(st.session_kind)]
        if st.time_remaining is not None:
            parts.append(fmt_clock(st.time_remaining))
        if me is not None:
            parts.append(f"Rd {me.laps + 1}")
        if st.track_temp is not None:
            parts.append(f"Strecke {st.track_temp:.0f}°")
        self._paint_all(p, "   ".join(parts))

    def paint_placeholder(self, p: QPainter) -> None:
        if self.locked:
            return
        if not self._blocks:
            self.on_data()
            self.relayout()
        self._paint_all(p, "Beispiel (kein Spiel läuft)")

    def _paint_all(self, p: QPainter, hdr: str) -> None:
        s = self.scale
        fs = self.fs
        rh = self.rh
        # Kopfzeile
        p.setFont(ov_font(fs * 1.1))
        hw = p.fontMetrics().horizontalAdvance(hdr) + 20 * s
        hh = rh * 1.25
        if not self.col_edit:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(HDR_BG)
            p.drawRoundedRect(QRectF(0, 0, hw, hh), 4 * s, 4 * s)
            text(p, 10 * s, 0, hw, hh, hdr, WHITE)

        y = hh + 6 * s
        cols = self._cols()
        # Breiter gezogen: der Platz geht an die Namen-Spalte
        extra = max(0.0, self.width() - 8 * s - self._gutter() - sum(w for _, w in cols))
        cols = [(n, w + extra if n == "name" else w) for n, w in cols]
        width = sum(w for _, w in cols)
        top = y
        # Erst alle festen Zeilenplätze ausrechnen, dann zeichnen: so können Zeilen beim
        # Positionswechsel zwischen ihren Plätzen gleiten (overlay/anim.py).
        blocks = []  # (Klasse, y Beschriftung, y Block, Höhe Block, Zeilen-Indizes)
        ys: list[float] = []
        flat = []  # (Zeile, k im Block, Block-Nr.)
        for b, (cls, rows) in enumerate(self._blocks):
            label_y = y
            y += self.label_h
            block_y = y
            idx = []
            for k, row in enumerate(rows):
                if row.gap_before:
                    y += 6 * s
                idx.append(len(ys))
                ys.append(y)
                flat.append((row, k, b))
                y += rh
            blocks.append((cls, label_y, block_y, y - block_y, idx))
            y += 6 * s
        draws = self._anim_draws(
            [r.car.car_id for r, _, _ in flat], [r.car.class_position for r, _, _ in flat]
        )
        by_key = {r.car.car_id: (r, k, b) for r, k, b in flat}
        for b, (cls, label_y, block_y, block_h, idx) in enumerate(blocks):
            self._class_label(p, cls, label_y, width)
            clip = QPainterPath()
            clip.addRoundedRect(QRectF(0, block_y, width, block_h), 4 * s, 4 * s)
            p.save()
            p.setClipPath(clip)
            # Feste Streifen darunter, damit beim Gleiten keine Lücken entstehen
            for n, i in enumerate(idx):
                row = flat[i][0]
                if row.gap_before:
                    p.fillRect(QRectF(0, ys[i] - 6 * s, width, 6 * s), GAP_BG)
                p.fillRect(QRectF(0, ys[i], width, rh), ROW_A if n % 2 == 0 else ROW_B)
            for d in draws:
                row, k, rb = by_key[d.key]
                if rb != b:
                    continue
                ry = y_at(ys, d.index, rh)
                p.setOpacity(d.alpha)
                self._paint_row(p, row, ry, k, cols, width)
                paint_glow(p, QRectF(0, ry, width, rh), d.glow)
                p.setOpacity(1.0)
            p.restore()
        if self.col_edit:
            self._paint_col_edit(p, cols, top, y - 6 * s)
        if not self.locked:
            self._paint_pencil(p)

    def _paint_col_edit(self, p: QPainter, cols, top: float, bottom: float) -> None:
        """Spalten-Modus: Namen über den Spalten, gestrichelte Linien zum Ziehen."""
        s, fs, hh = self.scale, self.fs, self.rh * 1.25
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(HDR_BG)
        p.drawRoundedRect(QRectF(0, 0, sum(w for _, w in cols), hh), 4 * s, 4 * s)
        x = 0.0
        p.setFont(ov_font(fs * 0.62, 600))
        dragging = self._col_drag[0] if self._col_drag else None
        for n, w in cols:
            active = n == (dragging or self._col_hover)
            p.save()
            p.setClipRect(QRectF(x, 0, w, hh))
            text(p, x, 0, w, hh, self.LABELS[n], YELLOW if active else DIM, CENTER)
            p.restore()
            x += w
            lo, hi = self.col_limits(n)
            cur = self.col_width(n)
            at_limit = cur <= lo + 0.01 or cur >= hi - 0.01
            line = YELLOW if not active else (RED if at_limit else WHITE)
            pen = QPen(line, (2.5 if active else 1.5) * max(1.0, s), Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawLine(QPointF(x - 0.5, 2 * s), QPointF(x - 0.5, bottom))
            p.setPen(Qt.PenStyle.NoPen)

    def _paint_pencil(self, p: QPainter) -> None:
        """Bleistift oben rechts: Spaltenbreiten bearbeiten an/aus."""
        r = self._pencil_rect()
        s = self.scale
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(YELLOW if self.col_edit else QColor(26, 30, 38, 235))
        p.drawRoundedRect(r, 4 * s, 4 * s)
        ink = QColor("#111") if self.col_edit else YELLOW
        p.translate(r.center())
        p.rotate(-45)
        L, W = r.width() * 0.62, r.width() * 0.2
        p.setBrush(ink)
        p.drawRect(QRectF(-L / 2 + W * 0.9, -W / 2, L - W * 0.9, W))  # Schaft
        p.drawPolygon(
            QPolygonF(
                [
                    QPointF(-L / 2 + W * 0.7, -W / 2),
                    QPointF(-L / 2, 0),
                    QPointF(-L / 2 + W * 0.7, W / 2),
                ]
            )
        )  # Spitze
        p.restore()

    def _class_label(self, p: QPainter, cls: str, y: float, width: float) -> None:
        s, fs, h = self.scale, self.fs, self.label_h
        col = class_color(cls)
        mode = style.current.class_label
        p.setPen(Qt.PenStyle.NoPen)
        if mode == "square":
            # design_1: kleines Quadrat in Klassenfarbe, Name in Textfarbe
            p.setFont(ov_font(fs * 0.8, 700))
            q = 0.45 * fs
            p.fillRect(QRectF(4 * s, y + (h - 2 * s - q) / 2, q, q), col)
            text(p, 4 * s + q + 0.45 * fs, y, width, h - 2 * s, cls or "?", WHITE)
            return
        if mode == "text":
            # design_2: Name in Klassenfarbe, fett und gesperrt
            f = ov_font(fs * 0.8, 800)
            f.setLetterSpacing(f.SpacingType.PercentageSpacing, 108)
            p.setFont(f)
            text(p, 2 * s, y, width, h - 2 * s, (cls or "?").upper(), col)
            return
        p.setFont(ov_font(fs * 0.8, 600))
        tw = p.fontMetrics().horizontalAdvance(cls or "?") + 14 * s
        p.setBrush(col)
        p.drawRoundedRect(QRectF(0, y, tw, h - 2 * s), 3 * s, 3 * s)
        text(p, 0, y, tw, h - 2 * s, cls or "?", QColor("#111"), CENTER)
        p.fillRect(QRectF(tw + 4 * s, y + h - 4 * s, width - tw - 4 * s, 2 * s), col)

    def _paint_row(self, p: QPainter, row, y: float, k: int, cols, width: float) -> None:
        s, fs, rh = self.scale, self.fs, self.rh
        c = row.car
        bg = ME_BG if c.is_player else (ROW_A if k % 2 == 0 else ROW_B)
        p.fillRect(QRectF(0, y, width, rh), bg)
        pos_mode = style.current.pos
        x = 0.0
        pad = 4 * s
        for name, w in cols:
            if name == "pos":
                p.setFont(ov_font(fs))
                pcol = WHITE
                if pos_mode == "filled":
                    # design_1: ganzes Feld in Klassenfarbe, Zahl dunkel
                    p.fillRect(QRectF(x, y, w, rh), class_color(c.car_class))
                    pcol = QColor("#111")
                elif pos_mode == "class":
                    pcol = class_color(c.car_class)
                text(p, x, y, w - 0.35 * fs, rh, str(c.class_position), pcol, RIGHT)
            elif name == "gain" and row.gained:
                up = row.gained > 0
                col = GAIN if up else LOSS
                self._chevron(p, x + 0.75 * fs, y + rh / 2, 0.3 * fs, up, col)
                p.setFont(ov_font(fs))
                text(p, x, y, w - pad / 2, rh, str(abs(row.gained)), col, RIGHT)
            elif name == "num":
                p.setFont(ov_font(fs, 600, italic=True))
                text(p, x, y, w - pad, rh, c.number, NUM, RIGHT)
            elif name == "name":
                f = ov_font(fs)
                p.setFont(f)
                avail = w - pad
                shown, over = fit_name(c.driver, avail, QFontMetricsF(f), self.name_mode)
                col = DIM if c.in_pits else WHITE
                if over:
                    # Läuft vor der nächsten Spalte weich aus
                    draw_fading_text(p, x + pad / 2, y, avail, rh, shown, col, min(2.0 * fs, avail))
                else:
                    text(p, x + pad / 2, y, w * 2, rh, shown, col)
            elif name == "logo":
                draw_logo(p, self.logos, c, x, y, w, rh)
            elif name in ("gap", "int"):
                p.setFont(ov_font(fs))
                val = row.gap if name == "gap" else row.interval
                if not val and c.class_position == 1:
                    text(p, x, y, w - pad, rh, name.upper(), WHITE, RIGHT)
                else:
                    text(p, x, y, w - pad, rh, val, WHITE, RIGHT)
            elif name == "last":
                p.setFont(ov_font(fs))
                text(p, x, y, w - pad, rh, fmt_lap_short(c.last_lap), WHITE, RIGHT)
                if row.last_kind:
                    p.fillRect(
                        QRectF(x + pad, y + rh - 3 * s, w - 2 * pad, 2.5 * s),
                        OB if row.last_kind == "ob" else PB,
                    )
            elif name == "tyre" and c.tyre_compound:
                tyre_dot(p, c.tyre_compound, x + w / 2, y + rh / 2, 0.38 * fs)
            elif name == "ve" and c.energy is not None:
                e = max(0.0, min(1.0, c.energy))
                col = GAIN if e > 0.3 else (ORANGE if e > 0.12 else RED)
                p.fillRect(QRectF(x + pad, y + rh * 0.2, 3.5 * s, rh * 0.6), col)
                p.setFont(ov_font(fs * 0.95))
                text(p, x, y, w - pad, rh, f"{e * 100:.0f}%", WHITE, RIGHT)
            elif name == "pit":
                self._pit_cell(p, c, row.stint, x, y, w, rh)
            elif name == "stops":
                p.setFont(ov_font(fs))
                text(p, x, y, w - pad, rh, str(c.pit_stops), WHITE, RIGHT)
            elif name in ("t1", "t2", "t3") and row.trend:
                k = ["t1", "t2", "t3"].index(name)
                v = row.trend[k] if k < len(row.trend) else None
                p.setFont(ov_font(fs))
                if k < len(row.trend) and (v is None or abs(v) >= 30):
                    # Runde ohne gültige Zeit oder mit Boxenstopp
                    text(p, x, y, w - pad, rh, "–", DIM, RIGHT)
                elif v is not None:
                    col = WHITE if abs(v) < 0.05 else (GAIN if v > 0 else LOSS)
                    text(p, x, y, w - pad, rh, f"{abs(v):.1f}", col, RIGHT)
            x += w
        if c.is_player:
            paint_me_marker(p, QRectF(0, y, width, rh), s, ME_BAR)

    def _pit_cell(self, p: QPainter, c: CarState, stint: int, x, y, w, rh) -> None:
        s, fs = self.scale, self.fs
        p.setFont(ov_font(fs))
        if c.in_garage:
            # Steht in der Garage (im Training meist): ruhig anzeigen, nicht gelb
            p.setFont(ov_font(fs * 0.75))
            text(p, x, y, w, rh, "GARAGE", DIM, CENTER)
        elif c.in_pits or c.pit_state in (PitState.STEHT, PitState.EINFAHRT, PitState.AUSFAHRT):
            p.fillRect(
                QRectF(x + 2 * s, y + 2 * s, w - 4 * s, rh - 4 * s), QColor(200, 150, 0, 220)
            )
            text(p, x, y, w, rh, "PIT", QColor("#111"), CENTER)
        elif c.pit_state == PitState.ANGEFORDERT:
            text(p, x + 3 * s, y, w, rh, "BOX", ORANGE)
        else:
            # Runden seit dem letzten Boxenbesuch (Stint), kein Boxen-Hinweis
            p.setFont(ov_font(fs * 0.55))
            text(p, x + 3 * s, y, w, rh, "STINT", DIM)
            p.setFont(ov_font(fs))
            text(p, x, y, w - 4 * s, rh, str(stint), STINT, RIGHT)

    @staticmethod
    def _chevron(p: QPainter, cx, cy, r, up: bool, col: QColor) -> None:
        p.setPen(
            QPen(
                col,
                r * 0.55,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        d = -1 if up else 1
        p.drawPolyline(
            QPolygonF(
                [
                    QPointF(cx - r, cy - d * r * 0.5),
                    QPointF(cx, cy + d * r * 0.5),
                    QPointF(cx + r, cy - d * r * 0.5),
                ]
            )
        )


# --- Relative -----------------------------------------------------------------


class RelativeOverlay(Overlay):
    key = "relative"
    title = "Relative"

    def __init__(self, scale: float = 1.0, logos: Logos | None = None) -> None:
        self.logos = logos or Logos(None)
        self._entries = []
        super().__init__(scale)
        self.anim = RowAnimator()

    @property
    def fs(self) -> float:
        return 16 * self.scale

    @property
    def rh(self) -> float:
        return 28 * self.scale

    @property
    def slots(self) -> int:
        """Zeilen für Autos: aus der Höhe, immer ungerade (eigenes Auto in der Mitte)."""
        n = int((max(self.height(), 1) - 2.4 * self.rh) / self.rh + 0.01)
        n = max(3, min(15, n))
        return n if n % 2 else n - 1

    def on_data(self) -> None:
        k = (self.slots - 1) // 2
        self._entries = (
            self.tracker.relative(self.state, k, k) if self.state and self.tracker else []
        )

    def preferred_size(self) -> tuple[float, float]:
        return 21 * self.fs, self.rh * (7 + 2.4)

    def min_size(self) -> tuple[float, float]:
        return 15 * self.fs, self.rh * (3 + 2.4)

    def paint_overlay(self, p: QPainter) -> None:
        st = self.state
        s, fs, rh = self.scale, self.fs, self.rh
        w = self.width()
        h = self.height()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(PANEL_BG)
        p.drawRoundedRect(QRectF(0, 0, w, h), 6 * s, 6 * s)
        # Kopf: Temperaturen, eigene VE
        p.setFont(ov_font(fs))
        head = []
        if st.air_temp is not None:
            head.append(f"Luft {st.air_temp:.0f}°C")
        if st.track_temp is not None:
            head.append(f"Strecke {st.track_temp:.0f}°C")
        ve = st.player.energy if st.player else None
        if st.spectating and st.player_car() is not None:
            ve = st.player_car().energy
        if ve is not None:
            head.append(f"VE {ve * 100:.1f}%")
        if st.spectating and st.player_car() is not None:
            # Beim Zuschauen ist der Fahrer wichtiger als die Temperaturen
            head = [h for h in head if h.startswith("VE")]
            head.append(f"Zuschauen: {st.player_car().driver}")
        text(p, 12 * s, 0, w - 24 * s, rh * 1.2, "   ".join(head), WHITE)
        top = rh * 1.2
        # Eigenes Auto immer in der Mitte, so viele Zeilen wie die Höhe hergibt
        n_slots = self.slots
        mid = n_slots // 2
        me_idx = next((n for n, e in enumerate(self._entries) if e.car.is_player), 0)
        for slot in range(n_slots):
            p.fillRect(QRectF(0, top + slot * rh, w, rh), ROW_A if slot % 2 == 0 else ROW_B)
        # Zeilen nach Platz; Lücken (weniger Autos als Plätze) bekommen Platzhalter
        by_slot: dict[int, object] = {}
        for k, e in enumerate(self._entries):
            slot = mid + k - me_idx
            if 0 <= slot < n_slots:
                by_slot[slot] = e
        keys = [by_slot[i].car.car_id if i in by_slot else ("leer", i) for i in range(n_slots)]
        poss = [by_slot[i].car.class_position if i in by_slot else 0 for i in range(n_slots)]
        by_key = {by_slot[i].car.car_id: (i, by_slot[i]) for i in by_slot}
        p.save()
        p.setClipRect(QRectF(0, top, w, n_slots * rh))
        for d in self._anim_draws(keys, poss):
            if d.key not in by_key:
                continue
            slot, e = by_key[d.key]
            y = top + d.index * rh
            p.setOpacity(d.alpha)
            self._paint_entry(p, e, slot, y, w)
            paint_glow(p, QRectF(0, y, w, rh), d.glow)
            p.setOpacity(1.0)
        p.restore()
        # Fuß: Runde, Restzeit (fest unten)
        y = top + n_slots * rh
        me = st.player_car()
        p.setFont(ov_font(fs))
        if me is not None:
            text(p, 12 * s, y, w, rh * 1.2, f"Runde: {me.laps + 1}", WHITE)
        if st.time_remaining is not None:
            text(
                p, 0, y, w - 12 * s, rh * 1.2, f"Rest: {fmt_clock(st.time_remaining)}", WHITE, RIGHT
            )

    def _paint_entry(self, p: QPainter, e, slot: int, y: float, w: float) -> None:
        s, fs, rh = self.scale, self.fs, self.rh
        c = e.car
        st = style.current
        if c.is_player:
            p.fillRect(QRectF(0, y, w, rh), REL_ME_BG)
            paint_me_marker(p, QRectF(0, y, w, rh), s, REL_ME_BAR)
            col = WHITE
        else:
            p.fillRect(QRectF(0, y, w, rh), ROW_A if slot % 2 == 0 else ROW_B)
            col = LAP_UP if e.lap_diff > 0 else (LAP_DOWN if e.lap_diff < 0 else WHITE)
            if c.in_pits:
                col = QColor(col.red(), col.green(), col.blue(), 140)
        if st.rel_stripe and not c.is_player:
            # design_1: Klassenfarbe als Streifen mit Verlauf am linken Rand
            cc = class_color(c.car_class)
            p.fillRect(QRectF(0, y, 0.25 * fs, rh), cc)
            g = QLinearGradient(0.25 * fs, 0, 2.9 * fs, 0)
            c0 = QColor(cc)
            c0.setAlpha(115)
            c1 = QColor(cc)
            c1.setAlpha(0)
            g.setColorAt(0.0, c0)
            g.setColorAt(1.0, c1)
            p.fillRect(QRectF(0.25 * fs, y, 2.65 * fs, rh), QBrush(g))
        pcol = col
        if st.pos == "class" and not c.is_player:
            pcol = class_color(c.car_class)
        p.setFont(ov_font(fs))
        text(p, 0, y, 2.6 * fs, rh, str(c.class_position), pcol, RIGHT)
        p.setFont(ov_font(fs, 600, italic=True))
        text(p, 2.9 * fs, y, 3.2 * fs, rh, f"#{c.number}", col, RIGHT)
        p.setFont(ov_font(fs))
        logo_x = w - 4.8 * fs
        name_w = max(2 * fs, logo_x - 6.8 * fs)
        p.save()
        p.setClipRect(QRectF(6.5 * fs, y, name_w, rh), Qt.ClipOperation.IntersectClip)
        text(p, 6.5 * fs, y, name_w * 2, rh, c.driver, col)
        p.restore()
        if c.in_pits:
            p.setFont(ov_font(fs * 0.65, 700))
            text(p, 6.5 * fs + name_w - 2.2 * fs, y, 2.2 * fs, rh, "PIT", ORANGE, RIGHT)
        draw_logo(p, self.logos, c, logo_x, y, 2 * fs, rh)
        p.setFont(ov_font(fs))
        gap = "0.0" if c.is_player else f"{e.gap:+.1f}".replace("-", "−")
        text(p, 0, y, w - 10 * s, rh, gap, col, RIGHT)


# --- Delta --------------------------------------------------------------------


class DeltaOverlay(Overlay):
    key = "delta"
    fast = True
    title = "Delta"
    needs_driver = True  # beim Zuschauen ausgeblendet: LMU liefert die Werte dann nicht
    RANGE = 1.0  # ± Sekunden Skala

    def __init__(self, scale: float = 1.0) -> None:
        self._hist: deque[float] = deque(maxlen=30)
        super().__init__(scale)

    def preferred_size(self) -> tuple[float, float]:
        return 330 * self.scale, 112 * self.scale

    def min_size(self) -> tuple[float, float]:
        return 200 * self.scale, 60 * self.scale

    def on_data(self) -> None:
        p = self.state.player if self.state else None
        if p is not None and p.delta_best is not None:
            self._hist.append(p.delta_best)

    def paint_overlay(self, p: QPainter) -> None:
        st = self.state
        s = self.scale
        w, h = self.width(), self.height()
        me = st.player_car()
        pl = st.player
        d = pl.delta_best if pl else None
        best = me.best_lap if me else None
        if best is None and self.locked:
            return  # noch keine gültige Runde: Delta ausblenden (Roberts Wunsch)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(PANEL_BG)
        p.drawRoundedRect(QRectF(0, 0, w, h), 6 * s, 6 * s)
        # Höher gezogen: Inhalt mittig. Zu flach: unten wird zuerst die geschätzte Runde,
        # dann die Bestzeit ausgeblendet.
        oy = max(0.0, (h - 112 * s) / 2)
        p.translate(0, oy)
        valid = (
            d is not None and best is not None and me is not None and not me.in_pits and abs(d) < 60
        )
        if not valid:
            p.setFont(ov_font(26 * s, 700))
            text(p, 0, 6 * s, w, 40 * s, "–.–––", DIM, CENTER)
        else:
            col = GAIN if d < 0 else RED
            p.setFont(ov_font(30 * s, 700))
            text(p, 0, 4 * s, w, 40 * s, f"{d:+.3f}".replace("-", "−"), col, CENTER)
            # Pfeil: gewinne ich gerade Zeit?
            if len(self._hist) >= 2:
                gaining = self._hist[-1] < self._hist[0]
                cx = w / 2 + 70 * s
                cy = 24 * s
                r = 7 * s
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(GAIN if gaining else RED)
                dy = -1 if gaining else 1
                p.drawPolygon(
                    QPolygonF(
                        [
                            QPointF(cx - r, cy - dy * r * 0.7),
                            QPointF(cx + r, cy - dy * r * 0.7),
                            QPointF(cx, cy + dy * r * 0.8),
                        ]
                    )
                )
        # Balken
        bx, by, bw, bh = 12 * s, 48 * s, w - 24 * s, 9 * s
        p.fillRect(QRectF(bx, by, bw, bh), QColor(255, 255, 255, 30))
        mid = bx + bw / 2
        if valid:
            frac = max(-1.0, min(1.0, d / self.RANGE))
            # Schneller (negativ) wächst nach links
            length = -frac * bw / 2
            p.fillRect(QRectF(mid, by, -length, bh).normalized(), GAIN if d < 0 else RED)
        p.fillRect(QRectF(mid - 1 * s, by - 3 * s, 2 * s, bh + 6 * s), WHITE)
        if h < 80 * s:
            return
        p.setFont(ov_font(12 * s))
        text(p, 12 * s, 62 * s, w, 18 * s, f"Bestzeit {fmt_lap(best)}", WHITE)
        if h < 108 * s:
            return
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.drawLine(QPointF(12 * s, 82 * s), QPointF(w - 12 * s, 82 * s))
        p.setFont(ov_font(11 * s, 700))
        text(p, 12 * s, 84 * s, w, 26 * s, "GESCHÄTZTE RUNDE", DIM)
        if valid:
            p.setFont(ov_font(22 * s, 700))
            text(p, 0, 84 * s, w - 12 * s, 26 * s, fmt_lap(best + d), GAIN if d < 0 else RED, RIGHT)


# --- Inputs -------------------------------------------------------------------


class InputsOverlay(Overlay):
    key = "inputs"
    fast = True
    title = "Inputs"
    needs_driver = True  # beim Zuschauen ausgeblendet: LMU liefert die Werte dann nicht
    WINDOW = 8.0  # Sekunden im Graphen

    def __init__(self, scale: float = 1.0) -> None:
        self._hist: deque[tuple[float, float, float, bool, bool]] = deque()
        super().__init__(scale)

    def preferred_size(self) -> tuple[float, float]:
        return 470 * self.scale, 110 * self.scale

    def min_size(self) -> tuple[float, float]:
        return 300 * self.scale, 64 * self.scale

    def on_data(self) -> None:
        st = self.state
        if st is None or st.player is None:
            return
        pl = st.player
        t = pl.input_time if pl.input_time is not None else st.wall_time
        # Zwei Datenwege (schnell 60 Hz, komplett 10 Hz) liefern leicht versetzte Zeiten.
        # Ein etwas älterer Wert wird nur übersprungen; neu anfangen nur bei echtem Rücksprung
        # (neue Session, Zurücksetzen auf die Strecke).
        if self._hist and t < self._hist[-1][0] - 2.0:
            self._hist.clear()
        if not self._hist or t > self._hist[-1][0]:
            self._hist.append((t, pl.throttle, pl.brake, pl.abs_active, bool(pl.tc_active)))
        while self._hist and self._hist[0][0] < t - self.WINDOW:
            self._hist.popleft()

    def paint_overlay(self, p: QPainter) -> None:
        st = self.state
        pl = st.player
        s = self.scale
        w, h = self.width(), self.height()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(PANEL_BG)
        p.drawRoundedRect(QRectF(0, 0, w, h), 6 * s, 6 * s)
        if pl is None:
            return
        # LED-Leisten: ABS gelb, TC blau
        led_w = 6 * s
        for i, on in enumerate((pl.abs_active, bool(pl.tc_active))):
            col = YELLOW if i == 0 else VE_BLUE
            lx = 6 * s if i == 0 else 6 * s + led_w + 2 * s
            p.fillRect(
                QRectF(lx, 10 * s, led_w, h - 20 * s), col if on else QColor(255, 255, 255, 25)
            )
        # Der Graph nimmt die ganze freie Breite und Höhe
        gx, gy, gh = 26 * s, 10 * s, h - 20 * s
        gw = max(60 * s, w - gx - 144 * s)
        p.fillRect(QRectF(gx, gy, gw, gh), QColor(255, 255, 255, 12))
        p.setPen(QPen(QColor(255, 255, 255, 25), 1))
        for q in (0.25, 0.5, 0.75):
            p.drawLine(QPointF(gx, gy + gh * q), QPointF(gx + gw, gy + gh * q))
        if len(self._hist) >= 2:
            t_end = self._hist[-1][0]

            def pt(t, v):
                return QPointF(gx + gw * (1 - (t_end - t) / self.WINDOW), gy + gh * (1 - v))

            for idx, col in ((1, THROTTLE), (2, BRAKE)):
                pts = [pt(e[0], e[idx]) for e in self._hist]
                line = QPolygonF(pts)
                fill = QPolygonF(line)
                fill.append(pt(t_end, 0))
                fill.prepend(pt(self._hist[0][0], 0))
                fc = QColor(col)
                fc.setAlpha(45)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(fc)
                p.drawPolygon(fill)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(col, 2 * s))
                p.drawPolyline(line)
                if idx == 2:  # Bremse gelb, wo ABS eingreift
                    abs_path = QPainterPath()
                    for k in range(1, len(pts)):
                        if self._hist[k][3]:
                            abs_path.moveTo(pts[k - 1])
                            abs_path.lineTo(pts[k])
                    if not abs_path.isEmpty():
                        p.setPen(QPen(YELLOW, 2.5 * s))
                        p.drawPath(abs_path)
        # Balken
        bx = gx + gw + 10 * s
        for i, (v, col) in enumerate(((pl.brake, BRAKE), (pl.throttle, THROTTLE))):
            x = bx + i * 22 * s
            p.fillRect(QRectF(x, gy, 16 * s, gh - 14 * s), QColor(255, 255, 255, 25))
            bh = (gh - 14 * s) * max(0.0, min(1.0, v))
            p.fillRect(
                QRectF(x, gy + gh - 14 * s - bh, 16 * s, bh),
                YELLOW if i == 0 and pl.abs_active else col,
            )
            p.setFont(ov_font(10 * s, 700))
            text(p, x - 4 * s, gy + gh - 13 * s, 24 * s, 13 * s, f"{v * 100:.0f}", WHITE, CENTER)
        # Lenkrad (falls Lenkung bekannt), Gang, Tempo
        cx = bx + 44 * s + (w - bx - 44 * s) / 2
        # Rechter Teil mittig in der Höhe; ist es zu flach, fällt zuerst das Lenkrad weg
        wheel = pl.steering is not None and h >= 100 * s
        block = 110 * s if wheel else 80 * s
        oy = (h - block) / 2 - (0 if wheel else 6 * s)
        if wheel:
            self._wheel(p, cx, oy + 26 * s, 15 * s, pl.steering)
        gear = {-1: "R", 0: "N"}.get(pl.gear, str(pl.gear))
        gy0 = oy + (38 * s if wheel else 14 * s)
        p.setFont(ov_font(30 * s, 700))
        text(p, cx - 40 * s, gy0, 80 * s, 36 * s, gear, WHITE, CENTER)
        p.setFont(ov_font(18 * s, 700))
        text(p, cx - 50 * s, gy0 + 32 * s, 100 * s, 22 * s, f"{pl.speed_kmh:.0f}", WHITE, CENTER)
        p.setFont(ov_font(10 * s))
        text(p, cx - 50 * s, gy0 + 50 * s, 100 * s, 14 * s, "km/h", DIM, CENTER)

    @staticmethod
    def _wheel(p: QPainter, cx, cy, r, steering: float) -> None:
        p.save()
        p.translate(cx, cy)
        p.rotate(steering * 270)  # ~540° Lenkbereich → halber Ausschlag
        p.setPen(QPen(WHITE, r * 0.28))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(0, 0), r, r)
        p.drawLine(QPointF(-r, 0), QPointF(r, 0))
        p.drawLine(QPointF(0, 0), QPointF(0, r))
        p.restore()


# --- VE & Sprit ---------------------------------------------------------------


class EnergyOverlay(Overlay):
    key = "energie"
    title = "VE & Sprit"

    def __init__(self, scale: float = 1.0) -> None:
        self._ve = None
        self._fuel = None
        # Einstellungen (im Boxenfunk-Fenster): Nachtanken bis zum Ende zeigen, Sicherheitsrunden
        self.show_refuel = True
        self.safety_laps = 1
        super().__init__(scale)

    def on_data(self) -> None:
        if self.state is None or self.tracker is None:
            self._ve = self._fuel = None
            return
        k = self.safety_laps
        self._ve = energy_view(self.state, self.tracker, "energy", safety_laps=k)
        self._fuel = energy_view(self.state, self.tracker, "fuel", safety_laps=k)

    def _refuel_rows(self) -> list:
        if not self.show_refuel:
            return []
        return [v for v in (self._ve, self._fuel) if v is not None and v.need_end is not None]

    def _refuel_h(self) -> float:
        n = len(self._refuel_rows())
        return (24 + n * 26) if n else 0

    def preferred_size(self) -> tuple[float, float]:
        s = self.scale
        rows = (1 if self._ve else 0) + (1 if self._fuel else 0)
        main = self._ve or self._fuel
        box = 92 if main and main.allowed_per_lap is not None else 0
        return 340 * s, (14 + rows * 36 + self._refuel_h() + box + 60) * s

    def min_size(self) -> tuple[float, float]:
        rows = max(1, (1 if self._ve else 0) + (1 if self._fuel else 0))
        return 300 * self.scale, (12 + rows * 36) * self.scale

    def paint_overlay(self, p: QPainter) -> None:
        s = self.scale
        w, h = self.width(), self.height()
        dx = w - 340 * s  # zusätzliche Breite: Zahlen rücken nach rechts
        rows = (1 if self._ve else 0) + (1 if self._fuel else 0)
        # Was nicht mehr in die Höhe passt, fällt weg: zuerst die Zeilen unten, dann der Kasten,
        # zuletzt „Nachtanken bis zum Ende“
        room = h - (12 + rows * 36) * s
        refuel_h = self._refuel_h() * s
        show_refuel = refuel_h > 0 and room >= refuel_h
        if show_refuel:
            room -= refuel_h
        show_box = room >= 92 * s
        show_lines = room - (92 * s if show_box else 0) >= 52 * s
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(PANEL_BG)
        p.drawRoundedRect(QRectF(0, 0, w, h), 6 * s, 6 * s)
        y = 8 * s
        # Der knappere Wert bekommt den gelben Rand
        lim = None
        if self._ve and self._fuel and self._ve.laps_left and self._fuel.laps_left:
            lim = "energy" if self._ve.laps_left <= self._fuel.laps_left else "fuel"
        for v in (self._ve, self._fuel):
            if v is None:
                continue
            if lim == v.kind:
                p.fillRect(QRectF(4 * s, y, 3 * s, 30 * s), YELLOW)
            label = "VE" if v.kind == "energy" else "SPRIT"
            p.setFont(ov_font(12 * s))
            text(p, 12 * s, y, 60 * s, 30 * s, label, WHITE)
            frac = v.level / v.capacity if v.capacity else 0
            bar = 100 * s + dx
            p.fillRect(QRectF(66 * s, y + 12 * s, bar, 6 * s), QColor(255, 255, 255, 30))
            p.fillRect(
                QRectF(66 * s, y + 12 * s, bar * max(0, min(1, frac)), 6 * s),
                VE_BLUE if v.kind == "energy" else ORANGE,
            )
            p.setFont(ov_font(19 * s, 700))
            val = f"{v.level * 100:.1f}" if v.kind == "energy" else f"{v.level:.1f}"
            unit = "%" if v.kind == "energy" else "L"
            text(p, 170 * s + dx, y, 70 * s, 30 * s, val, WHITE, RIGHT)
            p.setFont(ov_font(11 * s))
            text(p, 242 * s + dx, y + 3 * s, 20 * s, 30 * s, unit, DIM)
            p.setFont(ov_font(19 * s, 700))
            laps = f"{v.laps_left:.1f}" if v.laps_left is not None else "–"
            text(p, 250 * s + dx, y, 66 * s, 30 * s, laps, WHITE, RIGHT)
            p.setFont(ov_font(11 * s))
            text(p, 318 * s + dx, y + 3 * s, 20 * s, 30 * s, "Rd", DIM)
            y += 36 * s
        if show_refuel:
            y = self._paint_refuel(p, y, w)
        main = self._ve if lim != "fuel" and self._ve else self._fuel
        if show_box and main and main.allowed_per_lap is not None:
            ok = main.save_per_lap is not None and main.save_per_lap <= 0
            bg = QColor(40, 110, 60, 200) if ok else QColor(120, 40, 40, 200)
            edge = GAIN if ok else RED
            box = QRectF(10 * s, y, w - 20 * s, 84 * s)
            p.fillRect(box, bg)
            p.fillRect(QRectF(10 * s, y, 3 * s, 84 * s), edge)
            k = 100 if main.kind == "energy" else 1
            u = "%" if main.kind == "energy" else " L"
            name = "VE" if main.kind == "energy" else "SPRIT"
            p.setFont(ov_font(12 * s, 700))
            text(
                p,
                20 * s,
                y + 2 * s,
                w,
                18 * s,
                f"{name} PRO RUNDE · ZIEL {main.target_laps} RUNDEN",
                WHITE,
            )
            p.setFont(ov_font(11 * s))
            half = (w - 40 * s) / 2
            c2 = 30 * s + half
            text(p, 20 * s, y + 20 * s, half, 14 * s, "Diese Runde (geschätzt)", DIM, CENTER)
            text(p, c2, y + 20 * s, half, 14 * s, "Erlaubt (+1)", DIM, CENTER)
            p.setFont(ov_font(21 * s, 700))
            cur = main.est_per_lap if main.est_per_lap is not None else main.last_lap
            last = f"{cur * k:.2f}{u}" if cur is not None else "–"
            text(p, 20 * s, y + 34 * s, half, 26 * s, last, WHITE, CENTER)
            text(
                p,
                c2,
                y + 34 * s,
                half,
                26 * s,
                f"{main.allowed_per_lap * k:.2f}{u}",
                edge,
                CENTER,
            )
            p.setFont(ov_font(13 * s, 700))
            if main.save_per_lap is not None:
                msg = (
                    f"▼ {main.save_per_lap * k:.2f}{u} pro Runde sparen"
                    if not ok
                    else f"✓ passt ({-main.save_per_lap * k:.2f}{u} Luft)"
                )
                text(p, 10 * s, y + 60 * s, w - 20 * s, 22 * s, msg, edge, CENTER)
            y += 92 * s
        # Letzte Runde und Ø der letzten 5 Runden
        if not show_lines:
            return
        p.setFont(ov_font(13 * s))
        for label, attr in (
            ("Letzte Runde", "last_lap"),
            ("Schnitt letzte 5 Runden", "avg_per_lap"),
        ):
            parts = []
            if self._ve and getattr(self._ve, attr) is not None:
                parts.append(f"{getattr(self._ve, attr) * 100:.2f} %")
            if self._fuel and getattr(self._fuel, attr) is not None:
                parts.append(f"{getattr(self._fuel, attr):.2f} L")
            text(p, 12 * s, y, w, 26 * s, label, WHITE)
            text(p, 0, y, w - 12 * s, 26 * s, " · ".join(parts) or "–", WHITE, RIGHT)
            y += 26 * s

    def _paint_refuel(self, p: QPainter, y: float, w: float) -> float:
        """Wie viel jetzt nachtanken, um ins Ziel zu kommen (genau und mit Sicherheitsrunden)."""
        s = self.scale
        p.fillRect(QRectF(10 * s, y, w - 20 * s, 1 * s), QColor(255, 255, 255, 40))
        p.setFont(ov_font(11 * s, 700))
        text(p, 12 * s, y + 3 * s, w * 0.5, 18 * s, "NACHTANKEN BIS ZUM ENDE", DIM)
        p.setFont(ov_font(11 * s))
        col1, col2 = w * 0.42, w * 0.70
        cw = w * 0.27
        text(p, col1, y + 3 * s, cw, 18 * s, "genau", DIM, RIGHT)
        text(p, col2, y + 3 * s, cw, 18 * s, f"+{self.safety_laps} Rd", DIM, RIGHT)
        y += 22 * s
        for v in self._refuel_rows():
            k, u = (100, " %") if v.kind == "energy" else (1, " L")
            p.setFont(ov_font(12 * s))
            text(p, 12 * s, y, 80 * s, 24 * s, "VE" if v.kind == "energy" else "SPRIT", WHITE)
            p.setFont(ov_font(16 * s, 700))
            for x, val in ((col1, v.need_end), (col2, v.need_end_safe)):
                label = "reicht" if val <= 0 else f"{val * k:.1f}{u}"
                room = (v.capacity or 0) - v.level
                # Rot: passt beim Stopp jetzt nicht mehr hinein (mehr als ein Stopp nötig)
                col = GAIN if val <= 0 else (RED if v.capacity and val > room else WHITE)
                text(p, x, y, cw, 24 * s, label, col, RIGHT)
            if v.stops_needed and v.stops_needed > 1:
                p.setFont(ov_font(10 * s))
                text(p, 46 * s, y, 80 * s, 24 * s, f"{v.stops_needed} Stopps", RED)
            y += 26 * s
        return y + 2 * s


# --- Sprit-Rechner ------------------------------------------------------------

FC_AMBER = QColor("#f5b335")
FC_ROWS = {"Ø": RED, "QUALI": OB, "LAST": GAIN, "-1 LAP": ME_BAR}


class FuelCalcOverlay(Overlay):
    """Sprit-Rechner nach Roberts Vorlage (28.11.): Tank, Runden, und je Verbrauch
    (Ø, schnellste Runde, letzte Runde, eine Runde weniger) Nachtanken und Rest im Ziel.
    Rechenweg wie TinyPedal ``module_fuel`` (siehe ``core.views.fuel_calc_view``)."""

    key = "spritrechner"
    title = "Sprit-Rechner"
    needs_driver = True  # beim Zuschauen liefert LMU keinen Sprit

    W, HEAD, COLS, ROW, FOOT = 360, 32, 22, 28, 34

    def __init__(self, scale: float = 1.0) -> None:
        self._v = None
        super().__init__(scale)

    def on_data(self) -> None:
        self._v = fuel_calc_view(self.state, self.tracker) if self.state and self.tracker else None

    def preferred_size(self) -> tuple[float, float]:
        s = self.scale
        return self.W * s, (self.HEAD + self.COLS + 4 * self.ROW + self.FOOT + 6) * s

    def min_size(self) -> tuple[float, float]:
        return 260 * self.scale, self.HEAD * self.scale

    def paint_overlay(self, p: QPainter) -> None:
        v = self._v
        if v is None:
            return
        s = self.scale
        w, h = self.width(), self.height()
        fx = w / (self.W * s)  # gestreckte Breite: Spalten wandern mit
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(FC_BG)
        p.drawRoundedRect(QRectF(0, 0, w, h), 5 * s, 5 * s)

        # Kopfzeile: Zapfsäule, Liter, Tankbalken, Runden
        hh = self.HEAD * s
        self._pump(p, 16 * s, hh / 2, 8 * s)
        p.setFont(ov_font(19 * s, 700))
        lvl = f"{v.level:.1f}"
        text(p, 32 * s, 0, 80 * s, hh, lvl, WHITE)
        lw = p.fontMetrics().horizontalAdvance(lvl)
        p.setFont(ov_font(12 * s, 700))
        text(p, 34 * s + lw, 2 * s, 20 * s, hh, "L", WHITE)
        bx, bw = 124 * s * fx, 110 * s * fx
        by = hh / 2 - 2.5 * s
        p.fillRect(QRectF(bx, by, bw, 5 * s), QColor(255, 255, 255, 40))
        if v.capacity:
            frac = max(0.0, min(1.0, v.level / v.capacity))
            p.fillRect(QRectF(bx, by, bw * frac, 5 * s), RED)
            # Strich: so viel Sprit bräuchte man ab jetzt bis ins Ziel
            if v.need_finish is not None and 0 < v.need_finish <= v.capacity:
                mx = bx + bw * v.need_finish / v.capacity
                p.fillRect(QRectF(mx - 1 * s, by - 3 * s, 2 * s, 11 * s), WHITE)
        p.setFont(ov_font(11 * s, 700))
        text(p, 246 * s * fx, 0, 40 * s, hh, "LAPS", DIM)
        p.setFont(ov_font(15 * s, 700))
        total = f"{v.laps_total:.2f}" if v.laps_total is not None else "–"
        text(p, 0, 0, w - 10 * s, hh, f"{v.laps_done} / ≈ {total}", WHITE, RIGHT)
        p.fillRect(QRectF(0, hh, w, 1 * s), QColor(255, 255, 255, 30))

        # Spaltenköpfe
        cols = [(112, "PER LAP"), (196, "LAPS REMAIN"), (276, "REFUEL"), (330, "FUEL AT END")]
        cw = 84 * s * fx
        y = hh
        if y + self.COLS * s > h:
            return
        p.setFont(ov_font(9.5 * s, 700))
        for cx, name in cols:
            text(p, cx * s * fx - cw / 2, y, cw, self.COLS * s, name, DIM, CENTER)
        y += self.COLS * s

        # Zeilen
        rh = self.ROW * s
        for i, r in enumerate(v.rows):
            if y + rh > h:
                return
            p.fillRect(QRectF(0, y, w, rh), QColor(255, 255, 255, 16 if i % 2 == 0 else 6))
            p.fillRect(QRectF(5 * s, y + 5 * s, 3 * s, rh - 10 * s), FC_ROWS.get(r.label, WHITE))
            p.setFont(ov_font(13 * s, 700))
            text(p, 16 * s, y, 80 * s, rh, r.label, WHITE)
            p.setFont(ov_font(15 * s, 700))
            vals = [
                (f"{r.per_lap:.2f}" if r.per_lap and r.show_per_lap else "–", WHITE),
                (f"{r.laps_remain:.2f}" if r.laps_remain and r.show_per_lap else "–", WHITE),
                (f"+{r.refuel:.2f}" if r.refuel is not None else "–", FC_AMBER),
            ]
            if r.fuel_at_end is None:
                vals.append(("–", WHITE))
            else:
                e = r.fuel_at_end
                vals.append((f"{'+' if e >= 0 else '−'}{abs(e):.2f}", GAIN if e >= 0 else RED))
            for (cx, _), (val, col) in zip(cols, vals, strict=True):
                if val == "–":
                    col = DIM
                text(p, cx * s * fx - cw / 2, y, cw, rh, val, col, CENTER)
            y += rh

        # Fußzeile: so viel beim nächsten Stopp tanken
        fh = self.FOOT * s
        if y + fh > h:
            return
        y += 3 * s
        p.fillRect(QRectF(0, y, w, 1 * s), QColor(255, 255, 255, 30))
        cy = y + fh / 2
        p.fillRect(QRectF(10 * s, cy - 4 * s, 8 * s, 8 * s), RED)
        p.setFont(ov_font(13 * s, 700))
        text(p, 26 * s, y, 40 * s, fh, "BOX", DIM)
        p.setFont(ov_font(15 * s, 700))
        box = f"+{v.box:.1f} L" if v.box is not None else "–"
        text(p, 62 * s, y, 120 * s, fh, box, FC_AMBER if v.fits else RED)
        # Rechts: Haken = passt in einen Stopp, sonst Ausrufezeichen (Tank zu klein)
        ok = v.box is not None and v.fits
        self._box_icon(p, w - 40 * s, cy, ok, v.box is None)

    @staticmethod
    def _pump(p: QPainter, cx: float, cy: float, r: float) -> None:
        """Zapfsäule als einfaches Zeichen."""
        p.save()
        p.setPen(QPen(WHITE, r * 0.22))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(cx - r * 0.8, cy - r, r * 1.1, r * 2), r * 0.15, r * 0.15)
        p.drawLine(QPointF(cx - r * 0.8, cy - r * 0.2), QPointF(cx + r * 0.3, cy - r * 0.2))
        path = QPainterPath(QPointF(cx + r * 0.3, cy - r * 0.6))
        path.lineTo(cx + r * 0.75, cy - r * 0.3)
        path.lineTo(cx + r * 0.75, cy + r * 0.6)
        path.lineTo(cx + r * 0.95, cy + r * 0.6)
        path.lineTo(cx + r * 0.95, cy - r * 0.5)
        p.drawPath(path)
        p.restore()

    def _box_icon(self, p: QPainter, x: float, cy: float, ok: bool, empty: bool) -> None:
        s = self.scale
        col = DIM if empty else (GAIN if ok else RED)
        p.save()
        p.setPen(QPen(QColor(255, 255, 255, 60), 1 * s))
        p.setBrush(QColor(255, 255, 255, 14))
        p.drawRoundedRect(QRectF(x, cy - 11 * s, 30 * s, 22 * s), 3 * s, 3 * s)
        p.setPen(QPen(col, 2 * s))
        p.setBrush(Qt.BrushStyle.NoBrush)
        if empty:
            p.drawLine(QPointF(x + 10 * s, cy), QPointF(x + 20 * s, cy))
        elif ok:
            p.drawPolyline(
                QPolygonF(
                    [
                        QPointF(x + 9 * s, cy),
                        QPointF(x + 13.5 * s, cy + 4.5 * s),
                        QPointF(x + 21 * s, cy - 5 * s),
                    ]
                )
            )
        else:
            p.drawLine(QPointF(x + 15 * s, cy - 6 * s), QPointF(x + 15 * s, cy + 2 * s))
            p.drawPoint(QPointF(x + 15 * s, cy + 6 * s))
        p.restore()


# --- Flaggen ------------------------------------------------------------------

# Farben aus dem Flaggen-Muster: (Fläche, Schrift)
FLAG_COLORS = {
    "ziel": (QColor("#ffffff"), QColor("#111111")),
    "fcy": (QColor("#ffd21f"), QColor("#1d1700")),
    "gelb": (QColor("#ffd21f"), QColor("#1d1700")),
    "blau": (QColor("#2f7dff"), QColor("#ffffff")),
    "sprit": (QColor("#ff8a1f"), QColor("#1f0e00")),
    "pit": (QColor("#2fd34a"), QColor("#0b1a0e")),
    "gruen": (QColor("#2fd34a"), QColor("#0b1a0e")),
}

FLAG_SAMPLES = [Flag("gelb", "GELB", "▲ 230 m"), Flag("blau", "BLAU", "HYPERCAR  ▼ 1.4 s")]


class FlagsOverlay(Overlay):
    """Stapel aus Flaggen-Kacheln, nur die gerade gültigen (Rechenweg wie TinyPedal)."""

    key = "flaggen"
    title = "Flaggen"

    W, H, GAP = 260, 40, 6
    can_stretch_h = False  # Höhe ergibt sich aus der Zahl der Flaggen

    def __init__(self, scale: float = 1.0) -> None:
        self.logic = FlagState()
        self.flags: list[Flag] = []
        super().__init__(scale)

    def on_data(self) -> None:
        if self.state is None:
            self.flags = []
            return
        self.flags = self.logic.update(self.state, self.tracker)

    def _shown(self) -> list[Flag]:
        # Im Verschiebe-Modus Beispiel-Kacheln, damit man Platz und Größe sieht
        return self.flags or ([] if self.locked else FLAG_SAMPLES)

    def preferred_size(self) -> tuple[float, float]:
        n = max(1, len(self._shown()))
        return self.W * self.scale, (n * (self.H + self.GAP) - self.GAP) * self.scale

    def paint_placeholder(self, p: QPainter) -> None:
        if not self.locked:
            self.paint_overlay(p)

    def paint_overlay(self, p: QPainter) -> None:
        s = self.scale
        w, h, gap = self.width(), self.H * s, self.GAP * s
        y = 0.0
        for f in self._shown():
            bg, fg = FLAG_COLORS.get(f.kind, (DIM, WHITE))
            path = QPainterPath()
            path.addRoundedRect(QRectF(0, y, w, h), 5 * s, 5 * s)
            p.save()
            p.setClipPath(path)
            p.fillRect(QRectF(0, y, w, h), bg)
            ic = 42 * s
            if f.kind == "ziel":  # Karo
                sq = h / 4
                for i in range(int(ic / sq) + 1):
                    for j in range(4):
                        if (i + j) % 2 == 0:
                            p.fillRect(QRectF(i * sq, y + j * sq, sq, sq), QColor("#111"))
            else:
                p.fillRect(QRectF(0, y, ic, h), QColor(0, 0, 0, 24))
                self._flag_icon(p, ic / 2, y + h / 2, h * 0.3, fg)
            p.setFont(ov_font(16.5 * s, 700))
            text(p, ic + 10 * s, y, w, h, f.name, fg)
            p.setFont(ov_font(15 * s, 600))
            text(p, ic, y, w - ic - 11 * s, h, f.info, fg, RIGHT)
            p.restore()
            y += h + gap

    @staticmethod
    def _flag_icon(p: QPainter, cx: float, cy: float, r: float, col: QColor) -> None:
        pen = QPen(col, max(1.5, r * 0.22))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        x0 = cx - r * 0.8
        p.drawLine(QPointF(x0, cy - r), QPointF(x0, cy + r * 1.1))
        path = QPainterPath(QPointF(x0, cy - r))
        path.cubicTo(x0 + r * 0.7, cy - r * 1.4, x0 + r * 1.0, cy - r * 0.4, x0 + r * 1.7, cy - r)
        path.lineTo(x0 + r * 1.7, cy + r * 0.1)
        path.cubicTo(x0 + r * 1.0, cy + r * 0.5, x0 + r * 0.7, cy - r * 0.3, x0, cy + r * 0.1)
        p.drawPath(path)


# --- Reifen -------------------------------------------------------------------

TYRE_NAMES = ("VL", "VR", "HL", "HR")


class TyresOverlay(Overlay):
    """Vier Reifen: Lauffläche links/Mitte/rechts, Abnutzung, Druck, Bremse.

    Datenquellen und Farben wie TinyPedal (Widgets tyre_temperature, tyre_inner_layer,
    tyre_wear, tyre_pressure, brake_temperature): Farbe je nach Mischung (weich/mittel/hart/nass).
    """

    key = "reifen"
    title = "Reifen"
    needs_driver = True  # beim Zuschauen ausgeblendet: LMU liefert die Werte dann nicht

    def preferred_size(self) -> tuple[float, float]:
        return 340 * self.scale, 216 * self.scale

    def min_size(self) -> tuple[float, float]:
        return 200 * self.scale, 110 * self.scale

    def paint_overlay(self, p: QPainter) -> None:
        pl = self.state.player if self.state else None
        if pl is None or len(pl.tyre_temp_ico) < 4:
            return
        s = self.scale
        w, h = self.width(), self.height()
        pad = 5 * s
        tw, th = (w - 3 * pad) / 2, (h - 3 * pad) / 2
        for i in range(4):
            x = pad + (i % 2) * (tw + pad)
            y = pad + (i // 2) * (th + pad)
            self._tyre(p, i, pl, x, y, tw, th)

    def _tyre(self, p: QPainter, i: int, pl, x: float, y: float, tw: float, th: float) -> None:
        s = self.scale
        ctype = pl.tyre_compound_type[i] if i < len(pl.tyre_compound_type) else 0
        path = QPainterPath()
        path.addRoundedRect(QRectF(x, y, tw, th), 5 * s, 5 * s)
        p.fillPath(path, PANEL_BG)

        # Oben: drei Streifen Lauffläche (links / Mitte / rechts), Farbe nach Mischung
        m = 5 * s
        sh = min(24 * s, th * 0.3)
        sw = (tw - 2 * m) / 3
        ico = pl.tyre_temp_ico[i]
        p.setFont(ov_font(min(13 * s, sh * 0.62), 700))
        for k, t in enumerate(ico[:3]):
            r = QRectF(x + m + k * sw, y + m, sw - 1 * s, sh)
            p.fillRect(r, QColor(tyre_color(ctype, t)))
            text(p, r.x(), r.y(), r.width(), r.height(), f"{t:.0f}°", QColor("#111"), CENTER)

        body_y = y + m + sh + 4 * s
        foot_h = 18 * s if th >= 90 * s else 0.0  # Druck/Bremse nur, wenn genug Höhe da ist
        body_h = y + th - m - foot_h - body_y
        if body_h <= 4 * s:
            return

        # Links: Ring = Rest-Gummi, Mitte = Mischung (nur wenn breit genug)
        ring = tw >= 120 * s and body_h >= 28 * s
        tx = x + m
        if ring:
            rr = min(body_h, 50 * s) / 2 - 2 * s
            cx, cy = x + m + rr + 3 * s, body_y + body_h / 2
            wear = pl.tyre_wear[i] if i < len(pl.tyre_wear) else 1.0
            pen = QPen(QColor(255, 255, 255, 40), 4 * s)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            box = QRectF(cx - rr, cy - rr, 2 * rr, 2 * rr)
            p.drawEllipse(box)
            col = GAIN if wear > 0.5 else (YELLOW if wear > 0.25 else RED)
            pen.setColor(col)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            p.setPen(pen)
            p.drawArc(box, 90 * 16, int(-360 * 16 * max(0.0, min(1.0, wear))))
            p.setFont(ov_font(rr * 0.8, 700))
            sym = COMPOUND_SYMBOL.get(ctype, "?")
            text(
                p,
                box.x(),
                box.y(),
                box.width(),
                box.height(),
                sym,
                QColor(COMPOUND_COLOR.get(ctype, "#AAA")),
                CENTER,
            )
            tx = cx + rr + 8 * s

        # Rechts: Mittel der Lauffläche groß, darunter innere Schicht und Abnutzung
        avg = sum(ico[:3]) / max(1, len(ico[:3]))
        big = min(24 * s, body_h * 0.55)
        p.setFont(ov_font(big, 700))
        text(
            p,
            tx,
            body_y,
            x + tw - m - tx,
            body_h * 0.6,
            f"{avg:.0f}°",
            QColor(tyre_color(ctype, avg)),
        )
        if body_h >= 34 * s:
            inner = pl.tyre_inner[i] if i < len(pl.tyre_inner) else float("nan")
            wear = pl.tyre_wear[i] if i < len(pl.tyre_wear) else None
            p.setFont(ov_font(11 * s))
            parts = []
            if inner == inner:
                parts.append(f"innen {inner:.0f}°")
            if wear is not None:
                parts.append(f"{wear * 100:.0f}%")
            text(
                p, tx, body_y + body_h * 0.58, x + tw - m - tx, body_h * 0.42, "  ".join(parts), DIM
            )

        if foot_h:
            fy = y + th - m - foot_h
            p.setFont(ov_font(11 * s))
            if i < len(pl.tyre_pressure):
                text(p, x + m, fy, tw, foot_h, f"{pl.tyre_pressure[i]:.0f} kPa", WHITE)
            if i < len(pl.brake_temp):
                bt = pl.brake_temp[i]
                text(p, x, fy, tw - m, foot_h, f"Bremse {bt:.0f}°", QColor(brake_color(bt)), RIGHT)


ALL_OVERLAYS = (
    StandingsOverlay,
    RelativeOverlay,
    DeltaOverlay,
    InputsOverlay,
    EnergyOverlay,
    FuelCalcOverlay,
    FlagsOverlay,
    TyresOverlay,
)
