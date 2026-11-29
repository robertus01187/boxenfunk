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

from boxenfunk.core.delta import SMOOTH, DeltaTrace, FieldBest
from boxenfunk.core.flags import Flag, FlagState
from boxenfunk.core.heatmap import COMPOUND_COLOR, COMPOUND_SYMBOL, brake_color, tyre_color
from boxenfunk.core.revlights import RevState, lit_count, rev_state
from boxenfunk.core.revlights import led_color as rev_led_color
from boxenfunk.core.sectors import SectorLog, sector_edges, split
from boxenfunk.core.views import energy_view, fuel_calc_view, race_laps_left, standings_blocks
from boxenfunk.core.wheels import WheelSlip
from boxenfunk.model.race_state import CarState, PitState, SessionKind
from boxenfunk.overlay import style
from boxenfunk.overlay.anim import RowAnimator, y_at
from boxenfunk.overlay.base import (
    BRAKE,
    CENTER,
    DIM,
    GAIN,
    GAP_BG,
    HDR_BG,
    LAP_DOWN,
    LAP_UP,
    LEFT,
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
from boxenfunk.overlay.options import Opt, common_look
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


def header_item(key: str, st, tr, me: CarState | None) -> str:
    """Text eines Bausteins in Kopf- oder Fußzeile ("" = gerade kein Wert)."""
    import datetime

    pl = st.player
    if key == "sess":
        return session_letter(st.session_kind)
    if key == "time":
        return f"Rest {fmt_clock(st.time_remaining)}" if st.time_remaining is not None else ""
    if key == "clock":
        return datetime.datetime.now().strftime("%H:%M")
    if key == "air":
        return f"Luft {st.air_temp:.0f}°" if st.air_temp is not None else ""
    if key == "track":
        return f"Strecke {st.track_temp:.0f}°" if st.track_temp is not None else ""
    if key == "wet":
        return f"Nässe {st.wetness * 100:.0f}%" if st.wetness is not None else ""
    if key == "hum":
        return f"Feuchte {st.humidity * 100:.0f}%" if st.humidity is not None else ""
    if key == "grip":
        return f"Grip {GRIP_NAMES[st.grip]}" if st.grip in GRIP_NAMES else ""
    if key == "wind":
        if st.wind_speed is None:
            return ""
        d = f" {compass(st.wind_dir)}" if st.wind_dir is not None else ""
        return f"Wind {st.wind_speed * 3.6:.0f} km/h{d}"
    if key == "sky":
        return SKY_NAMES[st.sky] if st.sky is not None and 0 <= st.sky < len(SKY_NAMES) else ""
    if me is None:
        return ""
    if key == "klasse":
        return me.car_class
    if key == "sof":
        v = sof(st, me.car_class)
        return f"SoF {v}" if v else ""
    if key == "lapof":
        if st.max_laps:
            return f"Runde {min(me.laps + 1, st.max_laps)}/{st.max_laps}"
        return f"Runde {me.laps + 1}"
    if key == "laps":
        out = f"Rd {me.laps + 1}"
        left = race_laps_left(st, tr) if tr is not None else None
        if left is not None and st.track_length > 0:
            total = me.laps + me.lap_dist / st.track_length + left
            out += f"/≈{round(total)}"
        return out
    if key == "lap":
        return f"Runde: {me.laps + 1}"
    if key == "car":
        return me.model or me.car_class
    if key == "pos":
        n = sum(1 for c in st.cars if c.car_class == me.car_class)
        return f"P {me.class_position}/{n}"
    if key == "last":
        return f"Letzte {fmt_lap(me.last_lap)}" if me.last_lap else ""
    if key == "best":
        return f"Beste {fmt_lap(me.best_lap)}" if me.best_lap else ""
    if key == "stint":
        return f"Stint {tr.stint_laps(me)} Rd" if tr is not None else ""
    if key == "vecap":
        ve = pl.energy if pl is not None else me.energy
        return f"VE {ve * 100:.1f}%" if ve is not None and ve > 0 else ""
    if pl is None:
        return ""
    if key == "inc":
        if pl.incidents is not None:  # iRacing: Incidents / Grenze
            lim = f"/{st.incident_limit}" if st.incident_limit else ""
            return f"{pl.incidents}x{lim}"
        v = pl.track_limits_points
        return f"X {v:g}" if v is not None else ""
    if key == "oil":
        return f"Öl {pl.oil_temp:.0f}°" if pl.oil_temp else ""
    if key == "water":
        return f"Wasser {pl.water_temp:.0f}°" if pl.water_temp else ""
    if key == "fuelpct":
        if pl.fuel is None or not pl.fuel_capacity:
            return ""
        return f"Tank {pl.fuel / pl.fuel_capacity * 100:.0f}%"
    if key == "fuelL":
        return f"{pl.fuel:.1f} L" if pl.fuel is not None else ""
    if key == "fuelLaps":
        v = energy_view(st, tr, "fuel") if tr is not None else None
        return f"≈ {v.laps_left:.1f} Rd" if v is not None and v.laps_left else ""
    if key == "tyrewear":
        if not pl.tyre_wear:
            return ""
        return f"Reifen {sum(pl.tyre_wear) / len(pl.tyre_wear) * 100:.0f}%"
    if key == "brake":
        return f"BB {pl.brake_bias:.1f}" if pl.brake_bias is not None else ""
    if key == "delta":
        d = pl.delta_best
        return f"Δ {d:+.2f}".replace("-", "−") if d is not None and abs(d) < 60 else ""
    return ""


GRIP_NAMES = {
    "gruen": "grün",
    "niedrig": "niedrig",
    "mittel": "mittel",
    "hoch": "hoch",
    "voll": "voll",
    "alt": "übernommen",
}
# Wie TinyPedal cloud_coverage 0–10
SKY_NAMES = (
    "Klar",
    "Leicht bewölkt",
    "Teils bewölkt",
    "Überwiegend bewölkt",
    "Bedeckt",
    "Nieselregen",
    "Leichter Regen",
    "Bedeckt, leichter Regen",
    "Regen",
    "Starker Regen",
    "Gewitter",
)


def compass(rad: float) -> str:
    """Himmelsrichtung (N, NO, O, …) zu einem Winkel im Bogenmaß (0 = Norden)."""
    import math

    names = ("N", "NO", "O", "SO", "S", "SW", "W", "NW")
    return names[round(math.degrees(rad) % 360 / 45) % 8]


def sof(st, car_class: str) -> int | None:
    """Stärke des Feldes (nur iRacing): Formel von iRacing über die iRatings der Klasse."""
    import math

    irs = [c.irating for c in st.cars if c.car_class == car_class and c.irating]
    if not irs:
        return None
    k = 1600 / math.log(2)
    return round(k * math.log(len(irs) / sum(math.exp(-ir / k) for ir in irs)))


def spread_items(p: QPainter, items: list[str], x: float, y: float, w: float, h: float) -> None:
    """Infos über die ganze Breite verteilt: erstes ganz links, letztes ganz rechts, gleich
    große Abstände dazwischen. Passt es nicht, wird die Schrift kleiner statt sich zu überlappen."""
    n = len(items)
    if not n:
        return
    f = p.font()
    fm = QFontMetricsF(f)
    space = fm.horizontalAdvance("   ")
    need = sum(fm.horizontalAdvance(t) for t in items) + space * (n - 1)
    if need > w > 0:
        f.setPixelSize(max(6, int(f.pixelSize() * w / need)))
        p.setFont(f)
        fm = QFontMetricsF(f)
    widths = [fm.horizontalAdvance(t) for t in items]
    if n == 1:
        text(p, x, y, w, h, items[0], WHITE, CENTER)
        return
    gap = max(0.0, (w - sum(widths)) / (n - 1))
    cx = x
    for t, tw in zip(items, widths, strict=True):
        text(p, cx, y, tw + 2, h, t, WHITE)
        cx += tw + gap


def paint_license(p: QPainter, c: CarState, x: float, y: float, w: float, h: float, s: float):
    """iRacing-Lizenz wie im Stream-Bild: Rahmen in Lizenzfarbe, Buchstabe + iRating „4.5K“."""
    if not c.license and c.irating is None:
        return
    col = QColor(c.license_color) if c.license_color else QColor(DIM)
    if col.lightnessF() < 0.25:
        col = QColor(DIM)
    r = QRectF(x + 1.5 * s, y + h * 0.16, w - 3 * s, h * 0.68)
    fill = QColor(col)
    fill.setAlpha(45)
    p.setPen(QPen(col, 1.2 * s))
    p.setBrush(fill)
    p.drawRoundedRect(r, 3 * s, 3 * s)
    letter = c.license[:1]
    ir = f"{c.irating / 1000:.1f}K" if c.irating is not None else ""
    p.setFont(ov_font(r.height() * 0.62, 700))
    lw = r.height() * 0.75
    if letter:
        text(p, r.x() + 2 * s, r.y(), lw, r.height(), letter, col, CENTER)
    text(p, r.x() + lw, r.y(), r.width() - lw - 3 * s, r.height(), ir, WHITE, RIGHT)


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


# Box-Anzeige (Standings und Relative): Zustand -> (Name, Standardfarbe aus dem Entwurf)
PIT_STATES = (
    ("req", "Box angefordert", "#2f7dff"),
    ("in", "fährt in die Box", "#e2493b"),
    ("box", "steht in der Box", "#d4ae2c"),
    ("out", "fährt aus der Box", "#1fbf4a"),
)


def pit_options(tab: str) -> tuple[Opt, ...]:
    out = []
    for k, name, col in PIT_STATES:
        out.append(Opt(f"pit_{k}", f"„PIT“: {name}", "bool", k != "req", tab, group="Box-Anzeige"))
        out.append(Opt(f"pit_{k}_farbe", f"Farbe: {name}", "color", col, tab, group="Box-Anzeige"))
    return tuple(out)


def pit_kind(c: CarState) -> str:
    """Welcher Box-Zustand gerade gilt ("" = keiner)."""
    if c.in_garage:
        return ""
    if c.pit_state == PitState.ANGEFORDERT and not c.in_pits:
        return "req"
    if c.pit_state == PitState.EINFAHRT:
        return "in"
    if c.pit_state == PitState.AUSFAHRT:
        return "out"
    if c.in_pits or c.pit_state == PitState.STEHT:
        return "box"
    return ""


def pit_badge(o: Overlay, c: CarState) -> QColor | None:
    """Farbe der „PIT“-Marke, wenn dieser Zustand angezeigt werden soll."""
    k = pit_kind(c)
    if not k or not o.opt(f"pit_{k}"):
        return None
    return QColor(o.opt(f"pit_{k}_farbe") or "#d4ae2c")


def ink_on(bg: QColor) -> QColor:
    """Schrift, die auf dieser Fläche lesbar ist (dunkel auf hell, weiß auf dunkel)."""
    return QColor("#111111") if bg.lightnessF() > 0.55 else WHITE


SIZES = (("XS", "XS"), ("S", "S"), ("M", "M"), ("L", "L"))
SIZE_K = {"XS": 0.75, "S": 0.85, "M": 0.95, "L": 1.1}

STANDINGS_COLS = (
    ("pos", "Pos", "Platz in der Klasse"),
    ("gain", "±", "Plätze gewonnen/verloren seit dem Start"),
    ("num", "#", "Startnummer"),
    ("name", "Name", "Fahrername"),
    ("logo", "Marke", "Herstellerlogo (aus dem Logo-Ordner)"),
    ("pen", "PEN", "Offene Strafen (Anzahl)"),
    ("gap", "Abst.", "Abstand zum Klassenführenden"),
    ("int", "Int.", "Abstand zum Auto davor"),
    ("last", "Letzte", "Letzte Runde (grün = eigene Bestzeit, lila = schnellste der Klasse)"),
    ("tyre", "Reifen", "Reifenmischung (Farbe)"),
    ("ve", "VE", "Virtuelle Energie, die das Auto noch hat"),
    ("pit", "Box/Stint", "PIT in der Box, sonst Runden seit dem letzten Stopp"),
    ("stops", "Stopps", "Anzahl Boxenstopps"),
    ("trend", "Trend", "Rundenzeit-Unterschied der letzten 3 Runden (grün = du warst schneller)"),
    ("lic", "Lizenz", "Lizenz und iRating, z. B. „A 4.5K“ (nur iRacing)"),
)
STANDINGS_HDR = (
    ("sess", "Sitzung", "T, Q oder R"),
    ("time", "Restzeit", "Restzeit der Sitzung"),
    ("laps", "Runden", "Deine Runde / geschätzte Runden gesamt"),
    ("car", "Mein Auto", "Fahrzeugname"),
    ("air", "Luft", "Lufttemperatur"),
    ("track", "Strecke", "Streckentemperatur"),
    ("wet", "Nässe", "Nässe der Strecke in Prozent"),
    ("inc", "Track Limits / Incidents", "LMU: Track-Limits-Punkte, iRacing: Incidents / Grenze"),
    ("klasse", "Klasse", "Name deiner Klasse"),
    ("sof", "SoF", "Stärke des Feldes in deiner Klasse (nur iRacing)"),
    ("lapof", "Runde x/y", "Deine Runde / Runden gesamt (bei Rennen nach Runden)"),
    ("hum", "Feuchte", "Luftfeuchte (nur iRacing)"),
    ("grip", "Grip", "Gummi auf der Strecke (grün, niedrig, mittel, hoch)"),
    ("wind", "Wind", "Windstärke und Richtung (nur iRacing)"),
    ("sky", "Himmel", "Bewölkung oder Regen"),
    ("clock", "Uhrzeit", "Uhrzeit am PC"),
)


class StandingsOverlay(Overlay):
    key = "standings"
    title = "Standings"
    OPTIONS = (
        Opt(
            "klassen",
            "Zeigen",
            "choice",
            "alle",
            choices=(("alle", "Alle Klassen"), ("meine", "Nur meine Klasse")),
        ),
        Opt(
            "live",
            "Live-Positionen",
            "bool",
            False,
            hint="Im Rennen Plätze sofort tauschen, sobald ein Auto auf der Strecke vorbei ist, "
            "statt erst am nächsten Messpunkt des Spiels.",
        ),
        Opt("kopf", "Kopfzeile zeigen", "bool", True),
        Opt(
            "top",
            "Spitze (oben)",
            "int",
            3,
            lo=0,
            hi=10,
            suffix=" Plätze",
            group="Zeilen",
            hint="So viele Führende deiner Klasse stehen immer oben (TinyPedal: minimum_top_vehicles).",
        ),
        Opt(
            "um_mich",
            "Um mich herum",
            "int",
            2,
            lo=1,
            hi=7,
            suffix=" je Seite",
            group="Zeilen",
            hint="So viele Autos vor und hinter dir in deiner Klasse.",
        ),
        Opt(
            "andere_top",
            "Andere Klassen",
            "int",
            3,
            lo=0,
            hi=10,
            suffix=" Plätze",
            group="Zeilen",
            hint="Führende jeder anderen Klasse. 0 = andere Klassen ausblenden.",
        ),
        Opt(
            "luecke",
            "Abstand Spitze / um mich",
            "slider",
            6,
            lo=0,
            hi=30,
            suffix=" px",
            group="Zeilen",
        ),
        Opt(
            "schnitt",
            "Lücke durchsichtig",
            "bool",
            False,
            group="Zeilen",
            hint="An: echte Lücke, man sieht das Spiel durch. Aus: Lücke mit Hintergrund gefüllt.",
        ),
        Opt(
            "namen",
            "Zu lange Namen",
            "choice",
            "kuerzen",
            choices=(
                ("kuerzen", "Vorname abkürzen (M. Mustermann)"),
                ("ausblenden", "Weich ausblenden"),
            ),
        ),
        Opt(
            "kopf_bausteine",
            "Kopfzeile",
            "order",
            ("sess", "time", "laps", "track"),
            "Kopfzeile",
            STANDINGS_HDR,
            note="Bausteine mit der Maus ziehen: Reihenfolge ändern oder in die Ablage ziehen = ausblenden. Doppelklick schaltet ein/aus.",
        ),
        Opt(
            "kopf2_bausteine",
            "Kopfzeile 2",
            "order",
            (),
            "Kopfzeile",
            STANDINGS_HDR,
            note="Zweite Zeile unter der Kopfzeile (leer = keine). Zum Beispiel Wetter-Werte "
            "wie im Stream-Bild.",
        ),
        Opt("kopf_groesse", "Kopfzeile Größe", "choice", "L", "Kopfzeile", SIZES),
        Opt(
            "kopf_ausrichtung",
            "Ausrichtung",
            "choice",
            "links",
            "Kopfzeile",
            (
                ("links", "links"),
                ("mitte", "Mitte"),
                ("rechts", "rechts"),
                ("verteilt", "über die ganze Breite verteilt"),
            ),
        ),
        Opt(
            "spalten",
            "Spalten",
            "order",
            tuple(k for k, _, _ in STANDINGS_COLS if k != "lic"),
            "Fahrerzeile",
            STANDINGS_COLS,
            note="Spalten genauso ziehen wie die Kopfzeile. Fahre mit der Maus über einen Baustein, um zu sehen, was er bedeutet. Breiten stellst du mit dem Bleistift im Verschiebe-Modus ein.",
        ),
        *pit_options("Box & VE"),
        Opt("ve_ok", "VE-Balken: genug", "color", "#52e05a", "Box & VE", group="VE-Balken"),
        Opt(
            "ve_grenze1",
            "Orange unter",
            "int",
            30,
            "Box & VE",
            lo=5,
            hi=90,
            suffix=" %",
            group="VE-Balken",
        ),
        Opt("ve_mittel", "Farbe darunter", "color", "#ff9f1c", "Box & VE", group="VE-Balken"),
        Opt(
            "ve_grenze2",
            "Rot unter",
            "int",
            12,
            "Box & VE",
            lo=1,
            hi=60,
            suffix=" %",
            group="VE-Balken",
        ),
        Opt("ve_knapp", "Farbe darunter", "color", "#ff4040", "Box & VE", group="VE-Balken"),
        *common_look(bright=False),
        Opt(
            "meine_zeile",
            "Meine Zeile",
            "slider",
            100,
            "Hintergrund",
            lo=0,
            hi=100,
            suffix=" %",
            hint="Deckkraft deiner eigenen Zeile.",
        ),
        Opt(
            "hell_ungerade",
            "Helligkeit ungerade Zeilen",
            "slider",
            100,
            "Hintergrund",
            lo=50,
            hi=250,
            suffix=" %",
        ),
        Opt(
            "hell_gerade",
            "Helligkeit gerade Zeilen",
            "slider",
            100,
            "Hintergrund",
            lo=50,
            hi=250,
            suffix=" %",
        ),
        Opt(
            "hell_kopf",
            "Helligkeit Kopfzeile",
            "slider",
            100,
            "Hintergrund",
            lo=50,
            hi=250,
            suffix=" %",
        ),
        Opt(
            "farbe_gewinn",
            "Farbe Gewinn",
            "color",
            None,
            "Sonstiges",
            hint="Leer = Farbe des Styles.",
        ),
        Opt(
            "farbe_verlust",
            "Farbe Verlust",
            "color",
            None,
            "Sonstiges",
            hint="Leer = Farbe des Styles.",
        ),
    )

    # Spalten: (Name, Breite in Schrift-Einheiten)
    COLS = (
        ("pos", 2.2),
        ("gain", 2.7),
        ("num", 2.6),
        ("name", 9.0),
        ("logo", 2.0),
        ("pen", 2.2),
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
        ("lic", 4.2),
    )
    DEFAULT_W = dict(COLS)
    # Kurze Namen der Spalten, im Spalten-Bearbeitungsmodus über den Spalten
    LABELS = {
        "pos": "Pos",
        "gain": "+/-",
        "num": "Nr",
        "name": "Name",
        "logo": "Marke",
        "pen": "PEN",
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
        "lic": "Lizenz",
    }
    # Mindestbreite: der breiteste übliche Inhalt muss noch ganz hineinpassen.
    # (Beispieltext, Schriftgröße relativ, Zuschlag in Schrift-Einheiten)
    MIN_CONTENT = {
        "pos": ("88", 1.0, 0.55),
        "gain": ("8", 1.0, 1.55),
        "num": ("888", 1.0, 0.5),
        "logo": ("", 1.0, 1.4),
        "pen": ("8", 1.0, 1.3),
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
        "lic": ("A 8.8K", 0.8, 1.0),
    }
    NAME_MIN, NAME_MAX = 4.0, 30.0
    GRAB = 5  # so nah (Pixel) muss die Maus an einer gestrichelten Linie sein

    def __init__(self, scale: float = 1.0, logos: Logos | None = None) -> None:
        self.logos = logos or Logos(None)
        self._rows = 0
        self.col_widths: dict[str, float] = {}  # eigene Breiten (Schrift-Einheiten)
        self.col_edit = False  # Spalten-Bearbeitungsmodus (Bleistift)
        self._col_drag: tuple[str, float, float] | None = None  # Spalte, Maus-x, Breite
        self._col_hover: str | None = None
        super().__init__(scale)
        self.anim = RowAnimator()

    # Einstellungen „nur meine Klasse“ und „lange Namen“ (früher eigene Werte)
    @property
    def only_my_class(self) -> bool:
        return self.opts.get("klassen") == "meine"

    @only_my_class.setter
    def only_my_class(self, on: bool) -> None:
        self.opts["klassen"] = "meine" if on else "alle"

    @property
    def name_mode(self) -> str:
        return self.opts.get("namen", "kuerzen")

    @name_mode.setter
    def name_mode(self, mode: str) -> None:
        self.opts["namen"] = mode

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
        if self.state is not None and not any(c.license or c.irating for c in self.state.cars):
            skip.add("lic")  # LMU kennt keine Lizenzen
        order: list[str] = []
        for k in self.opts.get("spalten") or ():
            order += ["t1", "t2", "t3"] if k == "trend" else [k]
        return [
            (n, self.col_width(n) * self.fs) for n in order if n in self.DEFAULT_W and n not in skip
        ]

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
            top=self.opt("top"),
            around=self.opt("um_mich"),
            other_top=self.opt("andere_top"),
            only_my_class=self.only_my_class,
            live=bool(self.opt("live")),
        )

    @property
    def label_h(self) -> float:
        """Höhe der Klassen-Beschriftung über jedem Block."""
        return 0.8 * self.rh

    @property
    def hdr_lines(self) -> int:
        return 2 if self.opt("kopf2_bausteine") else 1

    @property
    def hdr_h(self) -> float:
        """Höhe der Kopfzeile (0, wenn ausgeschaltet; im Spalten-Modus immer da)."""
        if not self.opt("kopf") and not self.col_edit:
            return 0.0
        k = SIZE_K.get(self.opt("kopf_groesse"), 1.1) / 1.1
        return self.rh * 1.25 * k * (1 if self.col_edit else self.hdr_lines * 0.85 + 0.15)

    @property
    def gap_px(self) -> float:
        return self.opt("luecke") * self.scale

    def preferred_size(self) -> tuple[float, float]:
        width = sum(w for _, w in self._cols()) + 8 * self.scale + self._gutter()
        blocks = getattr(self, "_blocks", [])
        n = sum(len(r) for _, r in blocks)
        gaps = sum(1 for _, rows in blocks for r in rows if r.gap_before)
        hh = self.hdr_h
        height = (
            hh
            + (6 * self.scale if hh else 0)
            + n * self.rh
            + len(blocks) * (6 * self.scale + self.label_h)
            + gaps * self.gap_px
        )
        return width, max(height, self.rh * 3)

    def paint_overlay(self, p: QPainter) -> None:
        st = self.state
        me = st.player_car()
        lines = []
        for key in ("kopf_bausteine", "kopf2_bausteine"):
            parts = []
            for k in self.opt(key) or ():
                v = header_item(k, st, self.tracker, me)
                if v:
                    parts.append(v)
            lines.append(parts)
        self._paint_all(p, lines)

    def paint_placeholder(self, p: QPainter) -> None:
        if self.locked:
            return
        if not self._blocks:
            self.on_data()
            self.relayout()
        self._paint_all(p, [["Beispiel (kein Spiel läuft)"], []])

    def _paint_all(self, p: QPainter, hdr: list[list[str]]) -> None:
        s = self.scale
        fs = self.fs
        rh = self.rh
        # Kopfzeile (eine oder zwei Zeilen)
        hh = self.hdr_h
        cols = self._cols()
        lines = [ln for ln in hdr if ln][: self.hdr_lines]
        if hh and not self.col_edit and lines:
            k = SIZE_K.get(self.opt("kopf_groesse"), 1.1)
            p.setFont(ov_font(fs * k))
            fm = p.fontMetrics()
            full = sum(w for _, w in cols) + max(
                0.0, self.width() - 8 * s - self._gutter() - sum(w for _, w in cols)
            )
            spread = self.opt("kopf_ausrichtung") == "verteilt"
            if spread:
                hw = full
            else:
                hw = max(fm.horizontalAdvance("   ".join(ln)) for ln in lines) + 20 * s
            hx = {"mitte": (full - hw) / 2, "rechts": full - hw}.get(
                self.opt("kopf_ausrichtung"), 0
            )
            hx = max(0.0, hx)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self.bg(HDR_BG, "hell_kopf"))
            p.drawRoundedRect(QRectF(hx, 0, hw, hh), 4 * s, 4 * s)
            lh = hh / len(lines)
            for n, ln in enumerate(lines):
                ly = n * lh
                if n:
                    p.fillRect(
                        QRectF(hx + 6 * s, ly, hw - 12 * s, max(1.0, s)), QColor(255, 255, 255, 22)
                    )
                if spread:
                    spread_items(p, ln, hx + 10 * s, ly, hw - 20 * s, lh)
                else:
                    text(p, hx + 10 * s, ly, hw, lh, "   ".join(ln), WHITE)

        y = hh + 6 * s if hh else 0.0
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
                    y += self.gap_px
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
            gp = self.gap_px
            for n, i in enumerate(idx):
                row = flat[i][0]
                if row.gap_before and gp:
                    if self.opt("schnitt"):
                        # Echte Lücke: dort ist nichts gezeichnet, man sieht das Spiel
                        cut = QPainterPath()
                        cut.addRect(QRectF(0, ys[i] - gp, width, gp))
                        p.setClipPath(clip.subtracted(cut))
                        clip = clip.subtracted(cut)
                    else:
                        p.fillRect(QRectF(0, ys[i] - gp, width, gp), self.bg(GAP_BG))
                p.fillRect(QRectF(0, ys[i], width, rh), self._row_bg(n))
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

    def _row_bg(self, k: int) -> QColor:
        return self.bg(ROW_A, "hell_ungerade") if k % 2 == 0 else self.bg(ROW_B, "hell_gerade")

    def _paint_row(self, p: QPainter, row, y: float, k: int, cols, width: float) -> None:
        s, fs, rh = self.scale, self.fs, self.rh
        c = row.car
        gain_c, loss_c = self.col("farbe_gewinn", GAIN), self.col("farbe_verlust", LOSS)
        if c.is_player:
            p.fillRect(QRectF(0, y, width, rh), self._row_bg(k))
            me = self.bg(ME_BG, "")
            me.setAlpha(int(me.alpha() * self.opt("meine_zeile") / 100))
            p.fillRect(QRectF(0, y, width, rh), me)
        else:
            p.fillRect(QRectF(0, y, width, rh), self._row_bg(k))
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
                elif pos_mode == "strip":
                    # design_4: helle Spalte, Zahl fett links (Stream-Bild)
                    p.fillRect(QRectF(x, y, w, rh), QColor(255, 255, 255, 30))
                    p.setFont(ov_font(fs * 1.05, 800))
                    text(p, x + 0.35 * fs, y, w, rh, str(c.class_position), pcol)
                    x += w
                    continue
                text(p, x, y, w - 0.35 * fs, rh, str(c.class_position), pcol, RIGHT)
            elif name == "gain" and not row.gained and pos_mode == "strip":
                p.setFont(ov_font(fs))
                text(p, x, y, w - pad / 2, rh, "–", DIM, CENTER)
            elif name == "lic":
                paint_license(p, c, x, y, w, rh, s)
            elif name == "gain" and row.gained:
                up = row.gained > 0
                col = gain_c if up else loss_c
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
            elif name == "pen" and c.penalties:
                r = QRectF(x + 2 * s, y + 3 * s, w - 4 * s, rh - 6 * s)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(RED)
                p.drawRoundedRect(r, 3 * s, 3 * s)
                p.setFont(ov_font(fs * 0.85, 700))
                text(p, r.x(), r.y(), r.width(), r.height(), str(c.penalties), WHITE, CENTER)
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
                if e * 100 >= self.opt("ve_grenze1"):
                    col = self.col("ve_ok", GAIN)
                elif e * 100 >= self.opt("ve_grenze2"):
                    col = self.col("ve_mittel", ORANGE)
                else:
                    col = self.col("ve_knapp", RED)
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
                    col = WHITE if abs(v) < 0.05 else (gain_c if v > 0 else loss_c)
                    text(p, x, y, w - pad, rh, f"{abs(v):.1f}", col, RIGHT)
            x += w
        if c.is_player:
            paint_me_marker(p, QRectF(0, y, width, rh), s, ME_BAR)

    def _pit_cell(self, p: QPainter, c: CarState, stint: int, x, y, w, rh) -> None:
        s, fs = self.scale, self.fs
        p.setFont(ov_font(fs))
        badge = pit_badge(self, c)
        if c.in_garage:
            # Steht in der Garage (im Training meist): ruhig anzeigen, nicht gelb
            p.setFont(ov_font(fs * 0.75))
            text(p, x, y, w, rh, "GARAGE", DIM, CENTER)
        elif badge is not None:
            # Farbe je Zustand (angefordert, Einfahrt, steht, Ausfahrt) wie im Entwurf
            p.fillRect(QRectF(x + 2 * s, y + 2 * s, w - 4 * s, rh - 4 * s), badge)
            label = "BOX" if pit_kind(c) == "req" else "PIT"
            text(p, x, y, w, rh, label, ink_on(badge), CENTER)
        elif c.in_pits:
            p.setFont(ov_font(fs * 0.75))
            text(p, x, y, w, rh, "PIT", DIM, CENTER)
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


RELATIVE_ITEMS = (
    ("oil", "Öl", "Öltemperatur"),
    ("water", "Wasser", "Wassertemperatur"),
    ("fuelpct", "Tank %", "Tankinhalt in Prozent"),
    ("fuelL", "Sprit L", "Sprit im Tank"),
    ("fuelLaps", "Sprit Runden", "So viele Runden reicht der Sprit noch"),
    ("vecap", "VE", "Virtuelle Energie übrig"),
    ("air", "Luft", "Lufttemperatur"),
    ("track", "Strecke", "Streckentemperatur"),
    ("wet", "Nässe", "Nässe der Strecke in Prozent"),
    ("tyrewear", "Reifen", "Reifenzustand (Mittel der vier Reifen)"),
    ("brake", "Bremsbalance", "Bremsbalance vorne"),
    ("lap", "Runde", "Aktuelle Runde"),
    ("pos", "Platz", "Platz in der Klasse / Autos in der Klasse"),
    ("clock", "Uhrzeit", "Uhrzeit am PC"),
    ("sess", "Sitzung", "T, Q oder R"),
    ("time", "Restzeit", "Restzeit der Sitzung"),
    ("last", "Letzte", "Letzte Runde"),
    ("best", "Beste", "Beste Runde"),
    ("delta", "Delta", "Delta zur besten Runde"),
    ("stint", "Stint", "Runden seit dem letzten Stopp"),
    ("inc", "Track Limits / Incidents", "LMU: Track-Limits-Punkte, iRacing: Incidents / Grenze"),
    ("klasse", "Klasse", "Name deiner Klasse"),
    ("sof", "SoF", "Stärke des Feldes in deiner Klasse (nur iRacing)"),
    ("lapof", "Runde x/y", "Deine Runde / Runden gesamt (bei Rennen nach Runden)"),
    ("hum", "Feuchte", "Luftfeuchte (nur iRacing)"),
    ("grip", "Grip", "Gummi auf der Strecke (grün, niedrig, mittel, hoch)"),
    ("wind", "Wind", "Windstärke und Richtung (nur iRacing)"),
    ("sky", "Himmel", "Bewölkung oder Regen"),
)


class RelativeOverlay(Overlay):
    key = "relative"
    title = "Relative"
    OPTIONS = (
        Opt(
            "anzahl",
            "Autos vor / hinter mir",
            "choice",
            "auto",
            choices=(
                ("auto", "nach Höhe des Widgets"),
                *((str(k), f"je {k}") for k in range(1, 8)),
            ),
            hint="„nach Höhe“: so viele, wie in das Widget passen (an der Kante ziehen).",
        ),
        Opt("box_autos", "Autos in der Box zeigen", "bool", True),
        Opt("kopf", "Kopfzeile zeigen", "bool", True),
        Opt("fuss", "Fußzeile zeigen", "bool", True),
        Opt("kopf_groesse", "Kopf/Fuß Größe", "choice", "L", choices=SIZES),
        Opt(
            "kopf_verteilt",
            "Kopfzeile über die ganze Breite",
            "bool",
            False,
            hint="Infos der Kopfzeile wie die Fußzeile verteilen (links, Mitte, rechts).",
        ),
        Opt(
            "lizenz",
            "Lizenz + iRating",
            "bool",
            False,
            hint="Kästchen mit Lizenz und iRating vor dem Abstand, z. B. „A 4.5K“ (nur iRacing).",
        ),
        Opt(
            "kopf_bausteine",
            "Kopfzeile",
            "order",
            ("air", "track", "vecap"),
            "Kopfzeile",
            RELATIVE_ITEMS,
            note="Bausteine mit der Maus ziehen: Reihenfolge ändern oder in die Ablage ziehen = ausblenden. Doppelklick schaltet ein/aus.",
        ),
        Opt(
            "fuss_bausteine",
            "Fußzeile",
            "order",
            ("lap", "time"),
            "Fußzeile",
            RELATIVE_ITEMS,
            note="Die Fußzeile verteilt ihre Infos über die ganze Breite (links, Mitte, rechts).",
        ),
        *common_look(bright=False),
        Opt("meine_zeile", "Meine Zeile", "slider", 100, "Hintergrund", lo=0, hi=100, suffix=" %"),
        Opt(
            "hell_ungerade",
            "Helligkeit ungerade Zeilen",
            "slider",
            100,
            "Hintergrund",
            lo=50,
            hi=250,
            suffix=" %",
        ),
        Opt(
            "hell_gerade",
            "Helligkeit gerade Zeilen",
            "slider",
            100,
            "Hintergrund",
            lo=50,
            hi=250,
            suffix=" %",
        ),
        Opt(
            "hell_kopf",
            "Helligkeit Kopf/Fuß",
            "slider",
            100,
            "Hintergrund",
            lo=50,
            hi=250,
            suffix=" %",
        ),
        Opt(
            "farbe_ich",
            "Farbe meine Zeile",
            "color",
            None,
            "Sonstiges",
            hint="Leer = Farbe des Styles.",
        ),
        Opt(
            "farbe_vor",
            "Auto liegt Runden vor mir",
            "color",
            None,
            "Sonstiges",
            hint="Leer = Farbe des Styles.",
        ),
        Opt(
            "farbe_hinter",
            "Auto liegt Runden hinter mir",
            "color",
            None,
            "Sonstiges",
            hint="Leer = Farbe des Styles.",
        ),
        *pit_options("Sonstiges"),
    )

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
    def head_h(self) -> float:
        return self.rh * 1.2 if self.opt("kopf") else 0.0

    @property
    def foot_h(self) -> float:
        return self.rh * 1.2 if self.opt("fuss") else 0.0

    @property
    def fixed_k(self) -> int | None:
        v = self.opt("anzahl")
        return int(v) if v and v != "auto" else None

    @property
    def slots(self) -> int:
        """Zeilen für Autos: fest eingestellt oder aus der Höhe, immer ungerade (ich in der Mitte)."""
        if self.fixed_k is not None:
            return 2 * self.fixed_k + 1
        n = int((max(self.height(), 1) - self.head_h - self.foot_h) / self.rh + 0.01)
        n = max(3, min(15, n))
        return n if n % 2 else n - 1

    @property
    def can_stretch_h(self) -> bool:  # type: ignore[override]
        return self.fixed_k is None

    def on_data(self) -> None:
        k = (self.slots - 1) // 2
        if not (self.state and self.tracker):
            self._entries = []
            return
        if self.opt("box_autos"):
            self._entries = self.tracker.relative(self.state, k, k)
            return
        # Autos in der Box weglassen: weiter schauen und dann wieder auf k je Seite kürzen
        rows = self.tracker.relative(self.state, k + 12, k + 12)
        rows = [e for e in rows if e.car.is_player or not e.car.in_pits]
        me = next((i for i, e in enumerate(rows) if e.car.is_player), 0)
        self._entries = rows[max(0, me - k) : me + k + 1]

    def preferred_size(self) -> tuple[float, float]:
        n = self.slots if self.fixed_k is not None else 7
        return 21 * self.fs, self.rh * n + self.head_h + self.foot_h

    def min_size(self) -> tuple[float, float]:
        n = self.slots if self.fixed_k is not None else 3
        return 15 * self.fs, self.rh * n + self.head_h + self.foot_h

    def apply_opts(self) -> None:
        self.stretch_h = self.stretch_h if self.fixed_k is None else 1.0

    def _items(self, key: str) -> list[str]:
        st = self.state
        me = st.player_car()
        out = []
        for k in self.opt(key) or ():
            v = header_item(k, st, self.tracker, me)
            if v:
                out.append(v)
        return out

    def paint_overlay(self, p: QPainter) -> None:
        st = self.state
        s, fs, rh = self.scale, self.fs, self.rh
        w = self.width()
        h = self.height()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.bg(PANEL_BG, "hell_kopf"))
        p.drawRoundedRect(QRectF(0, 0, w, h), 6 * s, 6 * s)
        hk = SIZE_K.get(self.opt("kopf_groesse"), 1.1) / 1.1
        # Kopf: Bausteine aus den Einstellungen; beim Zuschauen zusätzlich der Fahrer
        top = self.head_h
        if top:
            head = self._items("kopf_bausteine")
            if st.spectating and st.player_car() is not None:
                head.append(f"Zuschauen: {st.player_car().driver}")
            p.setFont(ov_font(fs * hk))
            if self.opt("kopf_verteilt"):
                spread_items(p, head, 12 * s, 0, w - 24 * s, top)
            else:
                text(p, 12 * s, 0, w - 24 * s, top, "   ".join(head), WHITE)
        # Eigenes Auto immer in der Mitte, so viele Zeilen wie eingestellt bzw. wie Platz ist
        n_slots = self.slots
        mid = n_slots // 2
        me_idx = next((n for n, e in enumerate(self._entries) if e.car.is_player), 0)
        for slot in range(n_slots):
            p.fillRect(QRectF(0, top + slot * rh, w, rh), self._row_bg(slot))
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
        # Fuß: Infos über die ganze Breite verteilt (links, Mitte, rechts)
        fh = self.foot_h
        if not fh:
            return
        y = top + n_slots * rh
        foot = self._items("fuss_bausteine")
        p.setFont(ov_font(fs * hk))
        n = len(foot)
        inner = w - 24 * s
        cell = inner / max(1, n)
        for i, item in enumerate(foot):
            # Gleich breite Fächer: erstes links, letztes rechts, die anderen mittig
            align = LEFT if i == 0 else (RIGHT if i == n - 1 else CENTER)
            text(p, 12 * s + i * cell, y, cell, fh, item, WHITE, align)

    def _row_bg(self, k: int) -> QColor:
        return self.bg(ROW_A, "hell_ungerade") if k % 2 == 0 else self.bg(ROW_B, "hell_gerade")

    def _paint_entry(self, p: QPainter, e, slot: int, y: float, w: float) -> None:
        s, fs, rh = self.scale, self.fs, self.rh
        c = e.car
        st = style.current
        if c.is_player:
            me = QColor(self.col("farbe_ich", REL_ME_BG))
            me.setAlpha(int(me.alpha() * self.opt("meine_zeile") / 100))
            p.fillRect(QRectF(0, y, w, rh), self._row_bg(slot))
            p.fillRect(QRectF(0, y, w, rh), me)
            paint_me_marker(p, QRectF(0, y, w, rh), s, REL_ME_BAR)
            col = WHITE if me.lightnessF() < 0.62 or me.alpha() < 120 else QColor("#111111")
            if self.opt("farbe_ich") is None:
                col = WHITE
        else:
            p.fillRect(QRectF(0, y, w, rh), self._row_bg(slot))
            up, down = self.col("farbe_vor", LAP_UP), self.col("farbe_hinter", LAP_DOWN)
            col = up if e.lap_diff > 0 else (down if e.lap_diff < 0 else WHITE)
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
        if st.pos == "strip":
            p.fillRect(QRectF(0, y, 2.6 * fs, rh), QColor(255, 255, 255, 30))
            p.setFont(ov_font(fs * 1.05, 800))
            text(p, 0.4 * fs, y, 2.6 * fs, rh, str(c.class_position), pcol)
            p.setFont(ov_font(fs))
        else:
            text(p, 0, y, 2.6 * fs, rh, str(c.class_position), pcol, RIGHT)
        p.setFont(ov_font(fs, 600, italic=True))
        text(p, 2.9 * fs, y, 3.2 * fs, rh, f"#{c.number}", col, RIGHT)
        p.setFont(ov_font(fs))
        logo_x = w - 4.8 * fs
        lic_on = self.opt("lizenz") and (c.license or c.irating)
        name_w = max(2 * fs, logo_x - 6.8 * fs - (4.4 * fs if lic_on else 0.0))
        p.save()
        p.setClipRect(QRectF(6.5 * fs, y, name_w, rh), Qt.ClipOperation.IntersectClip)
        text(p, 6.5 * fs, y, name_w * 2, rh, c.driver, col)
        p.restore()
        badge = pit_badge(self, c)
        if badge is not None:
            bw = 2.4 * fs
            r = QRectF(6.5 * fs + name_w - bw, y + 4 * s, bw, rh - 8 * s)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(badge)
            p.drawRoundedRect(r, 3 * s, 3 * s)
            p.setFont(ov_font(fs * 0.62, 700))
            label = "BOX" if pit_kind(c) == "req" else "PIT"
            text(p, r.x(), r.y(), r.width(), r.height(), label, ink_on(badge), CENTER)
        draw_logo(p, self.logos, c, logo_x, y, 2 * fs, rh)
        if lic_on:
            paint_license(p, c, logo_x - 4.4 * fs, y, 4.2 * fs, rh, s)
        p.setFont(ov_font(fs))
        gap = "0.0" if c.is_player else f"{e.gap:+.1f}".replace("-", "−")
        text(p, 0, y, w - 10 * s, rh, gap, col, RIGHT)


# --- Delta --------------------------------------------------------------------


class DeltaOverlay(Overlay):
    key = "delta"
    fast = True
    title = "Delta"
    needs_driver = True  # beim Zuschauen ausgeblendet: LMU liefert die Werte dann nicht
    OPTIONS = (
        Opt(
            "vergleich",
            "Vergleich mit",
            "choice",
            "best",
            choices=(
                ("best", "Eigene Bestzeit"),
                ("last", "Letzte Runde"),
                ("stint", "Bestzeit im Stint"),
                ("field", "Beste im Feld"),
                ("optimal", "Optimale Runde"),
            ),
            hint="Eigene Bestzeit: Wert vom Spiel. Die anderen zeichnet Boxenfunk auf wie TinyPedal "
            "(erst ab der zweiten sauberen Runde). Beste im Feld: schnellste Runde deiner Klasse, "
            "seit Boxenfunk läuft. Optimale Runde: deine besten Sektoren zusammengesetzt.",
        ),
        Opt(
            "skala",
            "Skala",
            "choice",
            "1.0",
            choices=(("0.5", "± 0,5 s"), ("1.0", "± 1 s"), ("2.0", "± 2 s")),
        ),
        Opt(
            "richtung",
            "Schneller wächst nach",
            "choice",
            "links",
            choices=(("links", "links"), ("rechts", "rechts")),
        ),
        Opt("zahl", "Delta-Zahl", "bool", True, "Inhalt"),
        Opt("pfeil", "Trendpfeil", "bool", True, "Inhalt"),
        Opt("balken", "Balken", "bool", True, "Inhalt"),
        Opt("vergleichszeit", "Vergleichszeit", "bool", True, "Inhalt"),
        Opt(
            "sektoren",
            "Sektoren",
            "bool",
            True,
            "Inhalt",
            hint="Drei kleine Striche: in welchem Sektor der laufenden Runde du schneller (grün) "
            "oder langsamer (rot) warst als die Vergleichsrunde.",
        ),
        Opt("schaetzung", "Geschätzte Rundenzeit", "bool", True, "Inhalt"),
        Opt(
            "schaetzung_gross",
            "Geschätzte Zeit Größe",
            "choice",
            "gross",
            "Inhalt",
            (("klein", "klein"), ("gross", "groß")),
        ),
        Opt(
            "farbe_schneller",
            "Schneller",
            "color",
            None,
            "Farben & Hintergrund",
            hint="Leer = Farbe des Styles.",
        ),
        Opt(
            "farbe_langsamer",
            "Langsamer",
            "color",
            None,
            "Farben & Hintergrund",
            hint="Leer = Farbe des Styles.",
        ),
        *common_look("Farben & Hintergrund"),
    )

    def __init__(self, scale: float = 1.0) -> None:
        self._hist: deque[float] = deque(maxlen=30)
        self.trace = DeltaTrace()
        self.field = FieldBest()
        self._field_delta: float | None = None
        super().__init__(scale)

    def preferred_size(self) -> tuple[float, float]:
        return 330 * self.scale, 112 * self.scale

    def min_size(self) -> tuple[float, float]:
        return 200 * self.scale, 60 * self.scale

    def _ref(self) -> tuple[float | None, float | None]:
        """(Delta, Zeit der Vergleichsrunde) je nach Einstellung."""
        st = self.state
        me = st.player_car() if st else None
        pl = st.player if st else None
        mode = self.opt("vergleich")
        if mode == "last":
            return self.trace.delta["last"], me.last_lap if me else None
        if mode == "field":
            return self._field_delta, self.field.time
        if mode in ("stint", "optimal"):
            return self.trace.delta[mode], self.trace.ref(mode)[1]
        return (pl.delta_best if pl else None), (me.best_lap if me else None)

    def on_data(self) -> None:
        st = self.state
        p = st.player if st else None
        me = st.player_car() if st else None
        if p is not None and me is not None:
            self.trace.track_length = st.track_length
            self.trace.note_sector(me.sector, me.lap_dist)
            if self.opt("vergleich") == "field":
                self.field.update(st)
                self.trace.set_field(self.field.trace, self.field.time)
                # Gleiche Zeitbasis wie die Feld-Runden (in iRacing beginnt die Rundenzeit
                # des Spiels etwas nach dem Rundenzähler)
                d = self.field.delta_for(me.car_id)
                old = self._field_delta
                self._field_delta = (
                    None if d is None else d if old is None else old + SMOOTH * (d - old)
                )
            self.trace.update(
                me.laps,
                me.lap_dist,
                p.lap_time_current,
                p.speed_kmh / 3.6,
                p.input_time,
                me.in_pits,
                me.last_lap,
            )
        d, _ = self._ref() if st else (None, None)
        if d is not None:
            self._hist.append(d)

    def paint_overlay(self, p: QPainter) -> None:
        st = self.state
        s = self.scale
        w, h = self.width(), self.height()
        me = st.player_car()
        d, best = self._ref()
        if best is None and self.locked:
            return  # noch keine gültige Runde: Delta ausblenden (Roberts Wunsch)
        fast_c = self.col("farbe_schneller", GAIN)
        slow_c = self.col("farbe_langsamer", RED)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.bg(PANEL_BG))
        p.drawRoundedRect(QRectF(0, 0, w, h), 6 * s, 6 * s)
        # Höher gezogen: Inhalt mittig. Zu flach: unten wird zuerst die geschätzte Runde,
        # dann die Bestzeit ausgeblendet.
        oy = max(0.0, (h - 112 * s) / 2)
        p.translate(0, oy)
        valid = (
            d is not None and best is not None and me is not None and not me.in_pits and abs(d) < 60
        )
        if self.opt("zahl"):
            if not valid:
                p.setFont(ov_font(26 * s, 700))
                text(p, 0, 6 * s, w, 40 * s, "–.–––", DIM, CENTER)
            else:
                col = fast_c if d < 0 else slow_c
                p.setFont(ov_font(30 * s, 700))
                text(p, 0, 4 * s, w, 40 * s, f"{d:+.3f}".replace("-", "−"), col, CENTER)
        # Pfeil: gewinne ich gerade Zeit?
        if valid and self.opt("pfeil") and len(self._hist) >= 2:
            gaining = self._hist[-1] < self._hist[0]
            cx = w / 2 + 70 * s if self.opt("zahl") else w / 2
            cy = 24 * s
            r = 7 * s
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fast_c if gaining else slow_c)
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
        if self.opt("balken"):
            bx, by, bw, bh = 12 * s, 48 * s, w - 24 * s, 9 * s
            p.fillRect(QRectF(bx, by, bw, bh), QColor(255, 255, 255, 30))
            mid = bx + bw / 2
            if valid:
                frac = max(-1.0, min(1.0, d / float(self.opt("skala") or 1.0)))
                # Schneller (negativ) wächst nach links (oder rechts, wenn so eingestellt)
                length = frac * bw / 2 if self.opt("richtung") == "links" else -frac * bw / 2
                p.fillRect(QRectF(mid, by, length, bh).normalized(), fast_c if d < 0 else slow_c)
            p.fillRect(QRectF(mid - 1 * s, by - 3 * s, 2 * s, bh + 6 * s), WHITE)
        if self.opt("sektoren"):
            mode = self.opt("vergleich")
            if mode == "field":
                secs = self.trace.sectors("field", self.field.own(st.player_id))
            else:
                secs = self.trace.sectors("session" if mode == "best" else mode)
            sx, sy, sg = 12 * s, 60 * s, 4 * s
            sw = (w - 24 * s - 2 * sg) / 3
            for k, v in enumerate(secs):
                c = QColor(255, 255, 255, 40) if v is None else (fast_c if v < 0 else slow_c)
                p.fillRect(QRectF(sx + k * (sw + sg), sy, sw, 3 * s), c)
        if h < 80 * s:
            return
        if self.opt("vergleichszeit"):
            label = {
                "last": "Letzte",
                "stint": "Stint-Bestzeit",
                "field": "Feld-Beste",
                "optimal": "Optimal",
            }.get(self.opt("vergleich"), "Bestzeit")
            p.setFont(ov_font(12 * s))
            text(p, 12 * s, 64 * s, w, 17 * s, f"{label} {fmt_lap(best)}", WHITE)
        if h < 108 * s or not self.opt("schaetzung"):
            return
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.drawLine(QPointF(12 * s, 82 * s), QPointF(w - 12 * s, 82 * s))
        p.setFont(ov_font(11 * s, 700))
        text(p, 12 * s, 84 * s, w, 26 * s, "GESCHÄTZTE RUNDE", DIM)
        if valid:
            big = self.opt("schaetzung_gross") == "gross"
            p.setFont(ov_font((22 if big else 15) * s, 700))
            text(
                p,
                0,
                84 * s,
                w - 12 * s,
                26 * s,
                fmt_lap(best + d),
                fast_c if d < 0 else slow_c,
                RIGHT,
            )


# --- Inputs -------------------------------------------------------------------


WHEEL_DIR = Path(__file__).with_name("lenkraeder")
_wheel_svgs: dict[str, QSvgRenderer] = {}


def wheel_svg(form: str) -> QSvgRenderer | None:
    """Lenkrad-Zeichnung (overlay/lenkraeder, aus dem Design-Thread)."""
    if form not in _wheel_svgs:
        f = WHEEL_DIR / f"{form}.svg"
        r = QSvgRenderer(str(f)) if f.exists() else None
        _wheel_svgs[form] = r if r is not None and r.isValid() else None
    return _wheel_svgs[form]


class InputsOverlay(Overlay):
    key = "inputs"
    fast = True
    title = "Inputs"
    needs_driver = True  # beim Zuschauen ausgeblendet: LMU liefert die Werte dann nicht
    OPTIONS = (
        Opt(
            "fenster",
            "Zeitfenster",
            "slider",
            8,
            lo=2,
            hi=20,
            suffix=" s",
            hint="So viele Sekunden zeigt der Graph.",
        ),
        Opt("gas", "Gas-Linie", "bool", True, group="Graph"),
        Opt("bremse", "Brems-Linie", "bool", True, group="Graph"),
        Opt("kupplung", "Kupplungs-Linie", "bool", False, group="Graph"),
        Opt(
            "lenkung",
            "Lenkung-Linie",
            "bool",
            False,
            group="Graph",
            hint="Mitte = geradeaus, oben = rechts, unten = links.",
        ),
        Opt("balken", "Balken rechts", "bool", True, group="Rechts daneben"),
        Opt("gang", "Gang + Tempo", "bool", True, group="Rechts daneben"),
        Opt("lenkrad", "Lenkrad", "bool", True, group="Rechts daneben"),
        Opt(
            "lenkrad_form",
            "Lenkrad-Form",
            "choice",
            "einfach",
            choices=(("einfach", "Einfach (Ring)"), ("rund", "Rund"), ("f1", "F1"), ("gt", "GT")),
            group="Rechts daneben",
        ),
        Opt(
            "lenkrad_groesse",
            "Lenkrad-Größe",
            "slider",
            100,
            lo=60,
            hi=160,
            suffix=" %",
            group="Rechts daneben",
        ),
        Opt(
            "einheit",
            "Einheit",
            "choice",
            "kmh",
            choices=(("kmh", "km/h"), ("mph", "mph")),
            group="Rechts daneben",
        ),
        Opt("farbe_gas", "Gas", "color", None, "Linien & Farben", hint="Leer = Farbe des Styles."),
        Opt(
            "farbe_bremse",
            "Bremse",
            "color",
            None,
            "Linien & Farben",
            hint="Leer = Farbe des Styles.",
        ),
        Opt("farbe_kupplung", "Kupplung", "color", "#4a9fff", "Linien & Farben"),
        Opt("farbe_lenkung", "Lenkung", "color", "#e9ecf1", "Linien & Farben"),
        Opt("linie", "Linienstärke", "slider", 2, "Linien & Farben", lo=1, hi=5, suffix=" px"),
        Opt("flaeche", "Fläche unter Gas/Bremse", "bool", True, "Linien & Farben"),
        Opt("abs_markieren", "ABS markieren (Bremslinie)", "bool", True, "Linien & Farben"),
        Opt(
            "abs_farbe",
            "ABS-Farbe",
            "color",
            None,
            "Linien & Farben",
            hint="Leer = Farbe des Styles (gelb).",
        ),
        Opt("tc_markieren", "TC markieren (Gaslinie)", "bool", False, "Linien & Farben"),
        Opt("tc_farbe", "TC-Farbe", "color", "#3d8bfd", "Linien & Farben"),
        Opt(
            "leds",
            "LED-Leisten zeigen",
            "bool",
            True,
            "LEDs",
            hint="Links und rechts neben dem Graphen: links = linke Räder, rechts = rechte Räder, "
            "oben = vorne, unten = hinten. ABS und TC lassen alle LEDs flackern.",
        ),
        Opt(
            "led_form",
            "Form",
            "choice",
            "leiste",
            "LEDs",
            (("leiste", "Leiste"), ("rund", "Punkte rund"), ("eckig", "Punkte eckig")),
        ),
        Opt(
            "led_anzahl",
            "LEDs pro Leiste",
            "choice",
            "6",
            "LEDs",
            (("6", "6"), ("8", "8")),
            hint="Nur bei Punkten.",
        ),
        Opt(
            "led_aus",
            "Aus-Zustand",
            "choice",
            "leicht",
            "LEDs",
            (("leicht", "leicht sichtbar"), ("unsichtbar", "unsichtbar")),
        ),
        Opt(
            "lock_vorne",
            "Blockieren vorne",
            "bool",
            True,
            "LEDs",
            hint="Vorderrad blockiert: obere LEDs auf der Seite des Rades.",
        ),
        Opt(
            "lock_hinten",
            "Blockieren hinten",
            "bool",
            True,
            "LEDs",
            hint="Hinterrad blockiert: untere LEDs auf der Seite des Rades.",
        ),
        Opt("lock_farbe", "Farbe Blockieren", "color", "#ff3b30", "LEDs"),
        Opt(
            "spin",
            "Durchdrehen",
            "bool",
            True,
            "LEDs",
            hint="Rad dreht durch: LEDs dieses Rades (oben = vorne, unten = hinten).",
        ),
        Opt("spin_farbe", "Farbe Durchdrehen", "color", "#c86bff", "LEDs"),
        Opt(
            "schlupf",
            "Empfindlichkeit",
            "slider",
            15,
            "LEDs",
            lo=5,
            hi=40,
            suffix=" % Schlupf",
            hint="Ab wie viel Prozent Schlupf eine LED leuchtet, damit nicht jeder kleine "
            "Rutscher aufleuchtet.",
        ),
        Opt("led_abs_an", "ABS", "bool", True, "LEDs"),
        Opt(
            "led_abs",
            "ABS-Farbe",
            "color",
            None,
            "LEDs",
            hint="Leer = Farbe des Styles (gelb).",
        ),
        Opt("led_tc_an", "TC", "bool", True, "LEDs"),
        Opt(
            "led_tc",
            "TC-Farbe",
            "color",
            None,
            "LEDs",
            hint="Leer = Farbe des Styles (blau).",
        ),
        Opt(
            "schaltblitze",
            "Schaltblitze zeigen",
            "bool",
            False,
            "Schaltblitze",
            hint="LED-Reihe über den Inputs wie am Lenkrad: füllt sich mit der Drehzahl von grün "
            "über gelb nach rot und blinkt am Schaltpunkt (wie TinyPedal „RPM LED“).",
        ),
        Opt(
            "sb_seiten",
            "Anordnung",
            "choice",
            "beide",
            "Schaltblitze",
            (
                ("beide", "Außen → Mitte"),
                ("eine", "Links → rechts"),
            ),
        ),
        Opt(
            "sb_anzahl",
            "LEDs",
            "choice",
            "8",
            "Schaltblitze",
            (("6", "6"), ("8", "8"), ("10", "10"), ("12", "12")),
            hint="Bei „beide Seiten“ je Seite.",
        ),
        Opt(
            "sb_auto",
            "Schaltlichter des Autos nutzen",
            "bool",
            True,
            "Schaltblitze",
            hint="iRacing meldet, ab welcher Drehzahl die Lichter im Auto angehen und wo "
            "geschaltet wird. An = genau wie im Auto. Aus = eigener Startwert unten.",
        ),
        Opt(
            "sb_start",
            "Erste LED ab",
            "slider",
            84,
            "Schaltblitze",
            lo=50,
            hi=95,
            suffix=" %",
            hint="Anteil der Höchstdrehzahl, ab dem die erste LED leuchtet. Alle LEDs an und "
            "Blinken bei 96 % (wie TinyPedal).",
        ),
        Opt("sb_blinken", "Am Schaltpunkt blinken", "bool", True, "Schaltblitze"),
        Opt(
            "sb_begrenzer",
            "Tempobegrenzer blinkt",
            "bool",
            True,
            "Schaltblitze",
            hint="Boxen-Tempobegrenzer an: ganze Reihe blinkt in eigener Farbe.",
        ),
        Opt("sb_begrenzer_farbe", "Farbe Tempobegrenzer", "color", "#3d8bfd", "Schaltblitze"),
        Opt(
            "sb_aus",
            "Aus-Zustand",
            "choice",
            "leicht",
            "Schaltblitze",
            (("leicht", "leicht sichtbar"), ("unsichtbar", "unsichtbar")),
        ),
        *common_look(),
        Opt("gitter", "Gitterlinien", "bool", True, "Hintergrund"),
    )

    LED_HOLD = 0.15  # s: so lange leuchtet Blockieren/Durchdrehen nach (sonst kaum sichtbar)

    def __init__(self, scale: float = 1.0) -> None:
        self._hist: deque[tuple] = deque()
        self.slip = WheelSlip()
        self._lock_until = [0.0] * 4
        self._spin_until = [0.0] * 4
        super().__init__(scale)

    @property
    def window_s(self) -> float:
        return float(self.opt("fenster") or 8)

    def preferred_size(self) -> tuple[float, float]:
        return 470 * self.scale, 110 * self.scale + self.rev_h

    def min_size(self) -> tuple[float, float]:
        return 200 * self.scale, 64 * self.scale + self.rev_h

    @property
    def rev_h(self) -> float:
        """Höhe der Schaltblitz-Reihe oben (0 = aus)."""
        return 18 * self.scale if self.opt("schaltblitze") else 0.0

    def rev_colors(self, now: float) -> list[QColor | None]:
        """Farbe jeder Schaltblitz-LED von links nach rechts (None = aus)."""
        pl = self.state.player if self.state else None
        n = int(self.opt("sb_anzahl") or 8)
        both = self.opt("sb_seiten") != "eine"
        auto = self.opt("sb_auto")
        rs = rev_state(pl, None if auto else int(self.opt("sb_start") or 84))
        if rs.limiter and not self.opt("sb_begrenzer"):
            rs = RevState(0.0, False, False)
        side = n
        lit = lit_count(rs, side)
        blink_off = int(now / 0.08) % 2 == 1
        cols: list[QColor | None] = []
        for i in range(side):
            if i >= lit:
                cols.append(None)
            elif rs.limiter:
                cols.append(None if blink_off else self.col("sb_begrenzer_farbe", VE_BLUE))
            elif rs.shift and self.opt("sb_blinken") and blink_off:
                cols.append(None)
            else:
                cols.append(QColor(rev_led_color(i, side)))
        if both:
            return cols + cols[::-1]
        return cols

    def _paint_rev(self, p: QPainter, x: float, y: float, w: float, h: float) -> None:
        import time

        cols = self.rev_colors(time.monotonic())
        n = len(cols)
        both = self.opt("sb_seiten") != "eine"
        s = self.scale
        gap = 4 * s
        # Beide Seiten: in der Mitte etwas Abstand zwischen den Hälften (wie in der Vorlage)
        mid = 3 * gap if both else 0.0
        lw = (w - gap * (n - 1) - mid) / n
        off = QColor(255, 255, 255, 22) if self.opt("sb_aus") == "leicht" else None
        p.setPen(Qt.PenStyle.NoPen)
        for i, c in enumerate(cols):
            lx = x + i * (lw + gap) + (mid if both and i >= n // 2 else 0.0)
            r = QRectF(lx, y, lw, h)
            if c is None:
                if off is not None:
                    p.setBrush(off)
                    p.drawRoundedRect(r, h / 2, h / 2)
                continue
            glow = QColor(c)
            glow.setAlpha(70)
            p.setBrush(glow)
            p.drawRoundedRect(
                r.adjusted(-2 * s, -2 * s, 2 * s, 2 * s), h / 2 + 2 * s, h / 2 + 2 * s
            )
            p.setBrush(c)
            p.drawRoundedRect(r, h / 2, h / 2)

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
            steer = pl.steering if pl.steering is not None else 0.0
            self._hist.append(
                (
                    t,
                    pl.throttle,
                    pl.brake,
                    pl.abs_active,
                    bool(pl.tc_active),
                    pl.clutch or 0.0,
                    0.5 + max(-1.0, min(1.0, steer)) / 2,
                )
            )
        while self._hist and self._hist[0][0] < t - self.window_s:
            self._hist.popleft()
        # Blockieren / Durchdrehen (nur LMU liefert Raddrehzahlen), wie TinyPedal nur beim
        # Bremsen bzw. Gasgeben
        self.slip.update(pl.wheel_rot, pl.speed_kmh / 3.6, t)
        thr = (self.opt("schlupf") or 15) / 100
        lock = self.slip.locked(thr) if pl.brake > 0.02 else [False] * 4
        spin = self.slip.spinning(thr) if pl.throttle > 0.02 else [False] * 4
        for i in range(4):
            if lock[i]:
                self._lock_until[i] = t + self.LED_HOLD
            if spin[i]:
                self._spin_until[i] = t + self.LED_HOLD

    def led_colors(self, side: int, n: int, now: float, flicker: bool) -> list[QColor | None]:
        """Farbe jeder LED einer Leiste (side 0 = links, 1 = rechts; oben vorne, unten hinten)."""
        pl = self.state.player if self.state else None
        cols: list[QColor | None] = [None] * n
        if pl is None:
            return cols
        if flicker:
            if self.opt("led_abs_an") and pl.abs_active:
                cols = [self.col("led_abs", YELLOW)] * n
            if self.opt("led_tc_an") and pl.tc_active:
                cols = [self.col("led_tc", VE_BLUE)] * n
        half = n // 2
        t = self._hist[-1][0] if self._hist else now
        for wheel in (side, side + 2):  # VL/VR, dann HL/HR
            front = wheel < 2
            rng = range(0, half) if front else range(half, n)
            c = None
            if self._spin_until[wheel] > t and self.opt("spin"):
                c = self.col("spin_farbe", QColor("#c86bff"))
            if self._lock_until[wheel] > t and self.opt("lock_vorne" if front else "lock_hinten"):
                c = self.col("lock_farbe", QColor("#ff3b30"))
            if c is not None:
                for i in rng:
                    cols[i] = c
        return cols

    def _leds(self, p: QPainter, x: float, y: float, w: float, h: float, cols: list):
        off = QColor(255, 255, 255, 25) if self.opt("led_aus") == "leicht" else None
        form = self.opt("led_form")
        n = len(cols)
        if form == "leiste":
            # Zwei Abschnitte: oben vorne, unten hinten
            gap = 3 * self.scale
            hh = (h - gap) / 2
            for k in range(2):
                c = cols[0 if k == 0 else n - 1] or off
                if c is not None:
                    p.fillRect(QRectF(x, y + k * (hh + gap), w, hh), c)
            return
        step = h / n
        d = min(w, step * 0.78)
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(n):
            c = cols[i] or off
            if c is None:
                continue
            p.setBrush(c)
            r = QRectF(x + (w - d) / 2, y + i * step + (step - d) / 2, d, d)
            if form == "rund":
                p.drawEllipse(r)
            else:
                p.drawRoundedRect(r, d * 0.15, d * 0.15)

    def paint_overlay(self, p: QPainter) -> None:
        st = self.state
        pl = st.player
        s = self.scale
        w, h = self.width(), self.height()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.bg(PANEL_BG))
        p.drawRoundedRect(QRectF(0, 0, w, h), 6 * s, 6 * s)
        if pl is None:
            return
        rh = self.rev_h
        if rh:
            # Schaltblitze oben über die ganze Breite, der Rest rutscht darunter
            self._paint_rev(p, 10 * s, 8 * s, w - 20 * s, 7 * s)
            p.translate(0, rh)
            h -= rh
        thr_c = self.col("farbe_gas", THROTTLE)
        brk_c = self.col("farbe_bremse", BRAKE)
        abs_c = self.col("abs_farbe", YELLOW)
        # LED-Leisten links (linke Räder) und rechts (rechte Räder), wie im Entwurf
        gx = 10 * s
        if self.opt("leds"):
            import time

            led_w = 6 * s if self.opt("led_form") == "leiste" else 8 * s
            n = int(self.opt("led_anzahl") or 6)
            now = time.monotonic()
            flicker = int(now / 0.07) % 2 == 0
            for side, lx in ((0, 6 * s), (1, w - 6 * s - led_w)):
                self._leds(p, lx, 10 * s, led_w, h - 20 * s, self.led_colors(side, n, now, flicker))
            gx = 6 * s + led_w + 8 * s
            w -= led_w + 10 * s  # rechts Platz für die zweite Leiste
        # Rechts: Balken, Gang/Tempo, Lenkrad (nur was eingeschaltet ist)
        wheel = self.opt("lenkrad") and pl.steering is not None and h >= 100 * s
        right = (44 * s if self.opt("balken") else 0) + (
            100 * s if self.opt("gang") or wheel else 0
        )
        gy, gh = 10 * s, h - 20 * s
        gw = max(60 * s, w - gx - right - 10 * s)
        p.fillRect(QRectF(gx, gy, gw, gh), QColor(255, 255, 255, 12))
        if self.opt("gitter"):
            p.setPen(QPen(QColor(255, 255, 255, 25), 1))
            for q in (0.25, 0.5, 0.75):
                p.drawLine(QPointF(gx, gy + gh * q), QPointF(gx + gw, gy + gh * q))
        if len(self._hist) >= 2:
            t_end = self._hist[-1][0]
            win = self.window_s

            def pt(t, v):
                return QPointF(gx + gw * (1 - (t_end - t) / win), gy + gh * (1 - v))

            lw = float(self.opt("linie") or 2) * s
            lines = []
            if self.opt("lenkung"):
                lines.append((6, self.col("farbe_lenkung", WHITE), False))
            if self.opt("kupplung"):
                lines.append((5, self.col("farbe_kupplung", VE_BLUE), False))
            if self.opt("gas"):
                lines.append((1, thr_c, self.opt("flaeche")))
            if self.opt("bremse"):
                lines.append((2, brk_c, self.opt("flaeche")))
            for idx, col, fill_on in lines:
                pts = [pt(e[0], e[idx]) for e in self._hist]
                line = QPolygonF(pts)
                if fill_on:
                    fill = QPolygonF(line)
                    fill.append(pt(t_end, 0))
                    fill.prepend(pt(self._hist[0][0], 0))
                    fc = QColor(col)
                    fc.setAlpha(45)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(fc)
                    p.drawPolygon(fill)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(col, lw))
                p.drawPolyline(line)
                # Bremse gelb, wo ABS eingreift; Gas blau, wo TC eingreift
                mark = (
                    (3, abs_c)
                    if idx == 2 and self.opt("abs_markieren")
                    else (4, self.col("tc_farbe", VE_BLUE))
                    if idx == 1 and self.opt("tc_markieren")
                    else None
                )
                if mark is not None:
                    flag, mcol = mark
                    path = QPainterPath()
                    for k in range(1, len(pts)):
                        if self._hist[k][flag]:
                            path.moveTo(pts[k - 1])
                            path.lineTo(pts[k])
                    if not path.isEmpty():
                        p.setPen(QPen(mcol, lw + 0.5 * s))
                        p.drawPath(path)
        x0 = gx + gw + 10 * s
        # Balken
        if self.opt("balken"):
            for i, (v, col) in enumerate(((pl.brake, brk_c), (pl.throttle, thr_c))):
                x = x0 + i * 22 * s
                p.fillRect(QRectF(x, gy, 16 * s, gh - 14 * s), QColor(255, 255, 255, 25))
                bh = (gh - 14 * s) * max(0.0, min(1.0, v))
                p.fillRect(
                    QRectF(x, gy + gh - 14 * s - bh, 16 * s, bh),
                    abs_c if i == 0 and pl.abs_active else col,
                )
                p.setFont(ov_font(10 * s, 700))
                text(
                    p, x - 4 * s, gy + gh - 13 * s, 24 * s, 13 * s, f"{v * 100:.0f}", WHITE, CENTER
                )
            x0 += 44 * s
        if not (self.opt("gang") or wheel):
            return
        # Lenkrad, Gang, Tempo, mittig in der Höhe; ist es zu flach, fällt zuerst das Lenkrad weg
        cx = x0 + (w - x0) / 2
        gear_on = self.opt("gang")
        block = (60 * s if wheel else 0) + (66 * s if gear_on else 0)
        oy = (h - block) / 2
        if wheel:
            k = (self.opt("lenkrad_groesse") or 100) / 100
            self._wheel(p, cx, oy + 26 * s, 15 * s * k, pl.steering, self.opt("lenkrad_form"))
            oy += 48 * s
        if not gear_on:
            return
        gear = {-1: "R", 0: "N"}.get(pl.gear, str(pl.gear))
        p.setFont(ov_font(30 * s, 700))
        text(p, cx - 40 * s, oy - 4 * s, 80 * s, 36 * s, gear, WHITE, CENTER)
        mph = self.opt("einheit") == "mph"
        v = pl.speed_kmh / 1.609344 if mph else pl.speed_kmh
        p.setFont(ov_font(18 * s, 700))
        text(p, cx - 50 * s, oy + 28 * s, 100 * s, 22 * s, f"{v:.0f}", WHITE, CENTER)
        p.setFont(ov_font(10 * s))
        text(p, cx - 50 * s, oy + 46 * s, 100 * s, 14 * s, "mph" if mph else "km/h", DIM, CENTER)

    @staticmethod
    def _wheel(p: QPainter, cx, cy, r, steering: float, form: str = "einfach") -> None:
        p.save()
        p.translate(cx, cy)
        p.rotate(steering * 270)  # ~540° Lenkbereich → halber Ausschlag
        svg = wheel_svg(form) if form != "einfach" else None
        if svg is not None:
            vb = svg.viewBoxF()
            k = 2.3 * r / max(vb.width(), vb.height())
            ww, hh = vb.width() * k, vb.height() * k
            svg.render(p, QRectF(-ww / 2, -hh / 2, ww, hh))
        else:
            p.setPen(QPen(WHITE, r * 0.28))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(0, 0), r, r)
            p.drawLine(QPointF(-r, 0), QPointF(r, 0))
            p.drawLine(QPointF(0, 0), QPointF(0, r))
        p.restore()


# --- VE & Sprit ---------------------------------------------------------------


ENERGY_BLOCKS = (
    ("ve", "VE", "Virtuelle Energie: Rest + Restrunden"),
    ("fuel", "Sprit", "Sprit im Tank + Restrunden"),
    ("refuel", "Nachtanken bis zum Ende", "So viel jetzt nachtanken, um ins Ziel zu kommen"),
    ("plus1", "+1 Runde", "Verbrauch pro Runde, um eine Runde länger zu fahren"),
    ("last", "Letzte Runde", "Verbrauch der letzten Runde"),
    ("avg", "Ø Verbrauch", "Durchschnittlicher Verbrauch"),
    ("toend", "Bis ins Ziel", "So viel brauchst du noch bis zum Rennende"),
    ("pit", "Box in Runde", "Spätestens nach dieser Runde an die Box"),
)


class EnergyOverlay(Overlay):
    key = "energie"
    title = "VE & Sprit"
    OPTIONS = (
        Opt(
            "basis",
            "Rechnen mit",
            "choice",
            "knapper",
            choices=(("knapper", "Knapperer Wert"), ("ve", "VE"), ("sprit", "Sprit")),
            hint="Für „+1 Runde“: welcher Wert zählt. Knapperer Wert = der, der zuerst ausgeht.",
        ),
        Opt("ziel", "Ziel", "choice", "1", choices=(("1", "+1 Runde"), ("2", "+2 Runden"))),
        Opt(
            "restrunden",
            "Restrunden",
            "choice",
            "dezimal",
            choices=(("dezimal", "9,4"), ("ganz", "9")),
        ),
        Opt(
            "schnitt",
            "Durchschnitt über",
            "choice",
            "5",
            choices=(("3", "3 Runden"), ("5", "5 Runden"), ("10", "10 Runden")),
        ),
        Opt(
            "bausteine",
            "Bausteine",
            "order",
            ("ve", "fuel", "refuel", "plus1", "last", "avg"),
            "Bausteine",
            ENERGY_BLOCKS,
            note="Bausteine mit der Maus ziehen: oben = Ablage (ausgeblendet), unten = im Widget, von oben nach unten in dieser Reihenfolge. Doppelklick schaltet ein/aus.",
        ),
        Opt("sicherheit", "Sicherheitsrunden", "int", 1, "Nachtanken", lo=0, hi=5, suffix=" Rd"),
        Opt(
            "nt_spalten",
            "Spalten",
            "choice",
            "beide",
            "Nachtanken",
            (("beide", "genau + Sicherheit"), ("genau", "nur genau"), ("sicher", "nur Sicherheit")),
        ),
        Opt(
            "nt_zeilen",
            "Zeilen",
            "choice",
            "beide",
            "Nachtanken",
            (("beide", "VE und Sprit"), ("knapper", "nur knapperer Wert")),
        ),
        Opt(
            "nt_stopps",
            "Stopps anzeigen",
            "bool",
            True,
            "Nachtanken",
            hint="Reicht eine Füllung nicht, steht daneben, wie viele Stopps nötig sind.",
        ),
        Opt(
            "farbe_tanken",
            "Farbe „muss tanken“",
            "color",
            None,
            "Nachtanken",
            hint="Leer = weiß (rot, wenn es nicht in einen Stopp passt).",
        ),
        Opt(
            "farbe_passt",
            "Passt",
            "color",
            None,
            "Farben & Hintergrund",
            hint="Leer = Farbe des Styles.",
        ),
        Opt(
            "farbe_liften",
            "Mehr liften",
            "color",
            None,
            "Farben & Hintergrund",
            hint="Leer = Farbe des Styles.",
        ),
        Opt(
            "warnung",
            "Warnung ab",
            "int",
            3,
            "Farben & Hintergrund",
            lo=0,
            hi=10,
            suffix=" Runden",
            hint="Restrunden werden orange, wenn es nur noch so wenige sind. 0 = aus.",
        ),
        *common_look("Farben & Hintergrund"),
    )
    H = {"ve": 36, "fuel": 36, "plus1": 92, "last": 26, "avg": 26, "toend": 26, "pit": 26}

    def __init__(self, scale: float = 1.0) -> None:
        self._ve = None
        self._fuel = None
        self._show: dict[str, bool] = {}
        super().__init__(scale)

    # Frühere Einstellungen (Boxenfunk 0.6–0.8) als Eigenschaften
    @property
    def show_refuel(self) -> bool:
        return "refuel" in (self.opts.get("bausteine") or ())

    @show_refuel.setter
    def show_refuel(self, on: bool) -> None:
        b = [k for k in self.opts.get("bausteine") or () if k != "refuel"]
        if on:
            b.insert(min(2, len(b)), "refuel")
        self.opts["bausteine"] = b

    @property
    def safety_laps(self) -> int:
        return int(self.opts.get("sicherheit", 1))

    @safety_laps.setter
    def safety_laps(self, n: int) -> None:
        self.opts["sicherheit"] = int(n)

    def on_data(self) -> None:
        if self.state is None or self.tracker is None:
            self._ve = self._fuel = None
            return
        k = self.safety_laps
        n = int(self.opt("schnitt") or 5)
        plus = int(self.opt("ziel") or 1)
        b = self.opt("bausteine") or ()
        self._ve = energy_view(self.state, self.tracker, "energy", n, k, plus)
        self._fuel = energy_view(self.state, self.tracker, "fuel", n, k, plus)
        # VE- bzw. Sprit-Zeile ausgeschaltet: nur noch für die Rechnung, nicht als Zeile
        self._show = {"energy": "ve" in b, "fuel": "fuel" in b}

    def _lim(self) -> str | None:
        """Welcher Wert zuerst ausgeht ("energy"/"fuel")."""
        if self._ve and self._fuel and self._ve.laps_left and self._fuel.laps_left:
            return "energy" if self._ve.laps_left <= self._fuel.laps_left else "fuel"
        return None

    def _main(self):
        basis = self.opt("basis")
        if basis == "ve":
            return self._ve or self._fuel
        if basis == "sprit":
            return self._fuel or self._ve
        return self._ve if self._lim() != "fuel" and self._ve else self._fuel

    def _refuel_rows(self) -> list:
        rows = [v for v in (self._ve, self._fuel) if v is not None and v.need_end is not None]
        if self.opt("nt_zeilen") == "knapper" and len(rows) > 1:
            lim = self._lim()
            rows = [v for v in rows if v.kind == lim] or rows[:1]
        return rows

    def _block_h(self, key: str) -> float:
        if key == "refuel":
            n = len(self._refuel_rows())
            return (24 + n * 26) if n else 0
        if key in ("ve", "fuel"):
            v = self._ve if key == "ve" else self._fuel
            return self.H[key] if v is not None else 0
        if key == "plus1":
            m = self._main()
            return self.H[key] if m is not None and m.allowed_per_lap is not None else 0
        return self.H.get(key, 0)

    def preferred_size(self) -> tuple[float, float]:
        s = self.scale
        hs = sum(self._block_h(k) for k in self.opt("bausteine") or ())
        return 340 * s, (14 + max(hs, 36)) * s

    def min_size(self) -> tuple[float, float]:
        return 300 * self.scale, 48 * self.scale

    def _fmt_laps(self, v: float | None) -> str:
        if v is None:
            return "–"
        return f"{int(v)}" if self.opt("restrunden") == "ganz" else f"{v:.1f}"

    def paint_overlay(self, p: QPainter) -> None:
        s = self.scale
        w, h = self.width(), self.height()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.bg(PANEL_BG))
        p.drawRoundedRect(QRectF(0, 0, w, h), 6 * s, 6 * s)
        y = 8 * s
        # Bausteine von oben nach unten; was nicht mehr in die Höhe passt, fällt weg
        for key in self.opt("bausteine") or ():
            bh = self._block_h(key) * s
            if not bh:
                continue
            if y + bh > h + 1:
                break
            getattr(self, f"_b_{key}")(p, y, w)
            y += bh

    # -- Bausteine --

    def _bar(self, p: QPainter, v, y: float, w: float) -> None:
        s = self.scale
        dx = w - 340 * s  # zusätzliche Breite: Zahlen rücken nach rechts
        if self._lim() == v.kind:  # der knappere Wert bekommt den gelben Rand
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
        warn = self.opt("warnung")
        lcol = ORANGE if warn and v.laps_left is not None and v.laps_left <= warn else WHITE
        text(p, 250 * s + dx, y, 66 * s, 30 * s, self._fmt_laps(v.laps_left), lcol, RIGHT)
        p.setFont(ov_font(11 * s))
        text(p, 318 * s + dx, y + 3 * s, 20 * s, 30 * s, "Rd", DIM)

    def _b_ve(self, p: QPainter, y: float, w: float) -> None:
        self._bar(p, self._ve, y, w)

    def _b_fuel(self, p: QPainter, y: float, w: float) -> None:
        self._bar(p, self._fuel, y, w)

    def _b_plus1(self, p: QPainter, y: float, w: float) -> None:
        s = self.scale
        main = self._main()
        ok = main.save_per_lap is not None and main.save_per_lap <= 0
        ok_c, lift_c = self.col("farbe_passt", GAIN), self.col("farbe_liften", RED)
        edge = ok_c if ok else lift_c
        bg = QColor(edge)
        bg.setAlpha(70)
        box = QRectF(10 * s, y, w - 20 * s, 84 * s)
        p.fillRect(box, QColor(20, 24, 30, 160))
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
        text(p, c2, y + 20 * s, half, 14 * s, f"Erlaubt (+{self.opt('ziel')})", DIM, CENTER)
        p.setFont(ov_font(21 * s, 700))
        cur = main.est_per_lap if main.est_per_lap is not None else main.last_lap
        last = f"{cur * k:.2f}{u}" if cur is not None else "–"
        text(p, 20 * s, y + 34 * s, half, 26 * s, last, WHITE, CENTER)
        text(p, c2, y + 34 * s, half, 26 * s, f"{main.allowed_per_lap * k:.2f}{u}", edge, CENTER)
        p.setFont(ov_font(13 * s, 700))
        if main.save_per_lap is not None:
            msg = (
                f"▼ {main.save_per_lap * k:.2f}{u} pro Runde sparen"
                if not ok
                else f"✓ passt ({-main.save_per_lap * k:.2f}{u} Luft)"
            )
            text(p, 10 * s, y + 60 * s, w - 20 * s, 22 * s, msg, edge, CENTER)

    def _line(self, p: QPainter, y: float, w: float, label: str, value: str) -> None:
        s = self.scale
        p.setFont(ov_font(13 * s))
        text(p, 12 * s, y, w, 26 * s, label, WHITE)
        text(p, 0, y, w - 12 * s, 26 * s, value, WHITE, RIGHT)

    def _both(self, attr: str) -> str:
        parts = []
        if self._ve and self._show.get("energy", True) and getattr(self._ve, attr) is not None:
            parts.append(f"{getattr(self._ve, attr) * 100:.2f} %")
        if self._fuel and self._show.get("fuel", True) and getattr(self._fuel, attr) is not None:
            parts.append(f"{getattr(self._fuel, attr):.2f} L")
        return " · ".join(parts) or "–"

    def _b_last(self, p: QPainter, y: float, w: float) -> None:
        self._line(p, y, w, "Letzte Runde", self._both("last_lap"))

    def _b_avg(self, p: QPainter, y: float, w: float) -> None:
        self._line(
            p, y, w, f"Schnitt letzte {self.opt('schnitt')} Runden", self._both("avg_per_lap")
        )

    def _b_toend(self, p: QPainter, y: float, w: float) -> None:
        parts = []
        for v, k, u in ((self._ve, 100, " %"), (self._fuel, 1, " L")):
            if v is None or v.race_laps_left is None or not v.est_per_lap:
                continue
            parts.append(f"{v.race_laps_left * v.est_per_lap * k:.1f}{u}")
        self._line(p, y, w, "Bis ins Ziel", " · ".join(parts) or "–")

    def _b_pit(self, p: QPainter, y: float, w: float) -> None:
        st = self.state
        me = st.player_car() if st else None
        main = self._lim()
        v = self._ve if main == "energy" else (self._fuel or self._ve)
        val = "–"
        if me is not None and v is not None and v.laps_left is not None and st.track_length > 0:
            frac = me.lap_dist / st.track_length
            val = f"spätestens nach Runde {me.laps + int(frac + v.laps_left)}"
        self._line(p, y, w, "Box", val)

    def _b_refuel(self, p: QPainter, y: float, w: float) -> None:
        """Wie viel jetzt nachtanken, um ins Ziel zu kommen (genau und mit Sicherheitsrunden)."""
        s = self.scale
        p.fillRect(QRectF(10 * s, y, w - 20 * s, 1 * s), QColor(255, 255, 255, 40))
        p.setFont(ov_font(11 * s, 700))
        text(p, 12 * s, y + 3 * s, w * 0.5, 18 * s, "NACHTANKEN BIS ZUM ENDE", DIM)
        p.setFont(ov_font(11 * s))
        mode = self.opt("nt_spalten")
        cw = w * 0.27
        cols = []
        if mode in ("beide", "genau"):
            cols.append(("genau", "need_end"))
        if mode in ("beide", "sicher"):
            cols.append((f"+{self.safety_laps} Rd", "need_end_safe"))
        xs = [w * 0.70] if len(cols) == 1 else [w * 0.42, w * 0.70]
        for x, (label, _) in zip(xs, cols, strict=False):
            text(p, x, y + 3 * s, cw, 18 * s, label, DIM, RIGHT)
        y += 22 * s
        must = self.opt("farbe_tanken")
        for v in self._refuel_rows():
            k, u = (100, " %") if v.kind == "energy" else (1, " L")
            p.setFont(ov_font(12 * s))
            text(p, 12 * s, y, 80 * s, 24 * s, "VE" if v.kind == "energy" else "SPRIT", WHITE)
            p.setFont(ov_font(16 * s, 700))
            for x, (_, attr) in zip(xs, cols, strict=False):
                val = getattr(v, attr)
                label = "reicht" if val <= 0 else f"{val * k:.1f}{u}"
                room = (v.capacity or 0) - v.level
                # Rot: passt beim Stopp jetzt nicht mehr hinein (mehr als ein Stopp nötig)
                if val <= 0:
                    col = self.col("farbe_passt", GAIN)
                elif v.capacity and val > room:
                    col = RED
                else:
                    col = QColor(must) if must else WHITE
                text(p, x, y, cw, 24 * s, label, col, RIGHT)
            if self.opt("nt_stopps") and v.stops_needed and v.stops_needed > 1:
                p.setFont(ov_font(10 * s))
                text(p, 46 * s, y, 80 * s, 24 * s, f"{v.stops_needed} Stopps", RED)
            y += 26 * s


# --- Sprit-Rechner ------------------------------------------------------------

# Farbe je Zeile: Rollen aus dem Style (overlay/style.py), damit sie mit umschalten
FC_ROWS = {"Ø": RED, "QUALI": OB, "LAST": GAIN, "-1 LAP": ME_BAR}
FC_LINE = QColor(255, 255, 255, 40)  # Trennlinie wie im Widget VE & Sprit


class FuelCalcOverlay(Overlay):
    """Sprit-Rechner nach Roberts Vorlage (28.11.): Tank, Runden, und je Verbrauch
    (Ø, schnellste Runde, letzte Runde, eine Runde weniger) Nachtanken und Rest im Ziel.
    Rechenweg wie TinyPedal ``module_fuel`` (siehe ``core.views.fuel_calc_view``)."""

    key = "spritrechner"
    title = "Sprit-Rechner"
    needs_driver = True  # beim Zuschauen liefert LMU keinen Sprit
    ROWS = (
        ("Ø", "Ø", "Durchschnitt der letzten Runden"),
        ("QUALI", "QUALI", "Verbrauch deiner schnellsten Runde (volles Tempo)"),
        ("LAST", "LAST", "Verbrauch der letzten Runde"),
        ("-1 LAP", "-1 LAP", "Ø-Verbrauch, aber eine Runde weniger bis ins Ziel"),
    )
    OPTIONS = (
        Opt(
            "reserve",
            "Sicherheits-Reserve",
            "float",
            0.0,
            lo=0,
            hi=3,
            step=0.1,
            suffix=" Runden",
            hint="So viele Runden Sprit (Ø) kommen zusätzlich auf die BOX-Menge.",
        ),
        Opt(
            "schnitt",
            "Durchschnitt über",
            "choice",
            "5",
            choices=(("3", "3 Runden"), ("5", "5 Runden"), ("10", "10 Runden")),
        ),
        Opt("kopf", "Kopfzeile (Tank, Runden)", "bool", True, "Bausteine"),
        Opt("spaltenkoepfe", "Spaltenköpfe", "bool", True, "Bausteine"),
        Opt(
            "zeilen",
            "Zeilen",
            "order",
            ("Ø", "QUALI", "LAST", "-1 LAP"),
            "Bausteine",
            ROWS,
            note="Zeilen mit der Maus ziehen: Reihenfolge ändern oder in die Ablage ziehen = ausblenden. Doppelklick schaltet ein/aus.",
        ),
        Opt("box", "BOX-Zeile (so viel tanken)", "bool", True, "Bausteine"),
        Opt(
            "farbe_hervorhebung",
            "Hervorhebung (Nachtanken)",
            "color",
            None,
            "Farben & Hintergrund",
            hint="Leer = Farbe des Styles (wie Sprit im Widget VE & Sprit).",
        ),
        Opt(
            "farbe_warnung",
            "Warnung",
            "color",
            None,
            "Farben & Hintergrund",
            hint="Leer = Farbe des Styles (rot).",
        ),
        *common_look("Farben & Hintergrund"),
    )

    W, HEAD, COLS, ROW, FOOT = 360, 32, 22, 28, 34

    def __init__(self, scale: float = 1.0) -> None:
        self._v = None
        super().__init__(scale)

    def on_data(self) -> None:
        if not (self.state and self.tracker):
            self._v = None
            return
        self._v = fuel_calc_view(
            self.state,
            self.tracker,
            int(self.opt("schnitt") or 5),
            float(self.opt("reserve") or 0.0),
        )

    def _heights(self) -> tuple[float, float, float]:
        return (
            self.HEAD if self.opt("kopf") else 0,
            self.COLS if self.opt("spaltenkoepfe") else 0,
            self.FOOT + 6 if self.opt("box") else 6,
        )

    def preferred_size(self) -> tuple[float, float]:
        s = self.scale
        head, cols, foot = self._heights()
        n = len(self.opt("zeilen") or ())
        return self.W * s, max(self.ROW, head + cols + n * self.ROW + foot) * s

    def min_size(self) -> tuple[float, float]:
        return 260 * self.scale, self.HEAD * self.scale

    def paint_overlay(self, p: QPainter) -> None:
        v = self._v
        if v is None:
            return
        s = self.scale
        w, h = self.width(), self.height()
        fx = w / (self.W * s)  # gestreckte Breite: Spalten wandern mit
        # Rahmen wie die anderen Kasten-Widgets (VE & Sprit, Delta): Hintergrund des Styles
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.bg(PANEL_BG))
        p.drawRoundedRect(QRectF(0, 0, w, h), 6 * s, 6 * s)
        amber = self.col("farbe_hervorhebung", ORANGE)
        warn = self.col("farbe_warnung", RED)
        head_on, cols_on, _ = self._heights()
        hh = head_on * s
        if hh:
            self._paint_head(p, v, w, hh, fx)
        self._paint_body(p, v, w, h, hh, fx, cols_on, amber, warn)

    def _paint_head(self, p: QPainter, v, w: float, hh: float, fx: float) -> None:
        s = self.scale
        # Kopfzeile: Zapfsäule, Liter, Tankbalken, Runden
        self._pump(p, 16 * s, hh / 2, 8 * s)
        # Zahl und Einheit wie im Widget VE & Sprit (Zahl fett, Einheit klein und gedimmt)
        p.setFont(ov_font(19 * s, 700))
        lvl = f"{v.level:.1f}"
        text(p, 32 * s, 0, 80 * s, hh, lvl, WHITE)
        lw = p.fontMetrics().horizontalAdvance(lvl)
        p.setFont(ov_font(11 * s))
        text(p, 34 * s + lw, 3 * s, 20 * s, hh, "L", DIM)
        bx, bw = 124 * s * fx, 110 * s * fx
        by = hh / 2 - 3 * s
        p.fillRect(QRectF(bx, by, bw, 6 * s), QColor(255, 255, 255, 30))
        if v.capacity:
            frac = max(0.0, min(1.0, v.level / v.capacity))
            p.fillRect(QRectF(bx, by, bw * frac, 6 * s), ORANGE)
            # Strich: so viel Sprit bräuchte man ab jetzt bis ins Ziel
            if v.need_finish is not None and 0 < v.need_finish <= v.capacity:
                mx = bx + bw * v.need_finish / v.capacity
                p.fillRect(QRectF(mx - 1 * s, by - 3 * s, 2 * s, 11 * s), WHITE)
        # Runden rechtsbündig, „LAPS“ direkt davor (Abstand passt bei jeder Schrift)
        p.setFont(ov_font(15 * s, 700))
        total = f"{v.laps_total:.2f}" if v.laps_total is not None else "–"
        laps = f"{v.laps_done} / ≈ {total}"
        text(p, 0, 0, w - 12 * s, hh, laps, WHITE, RIGHT)
        lw = p.fontMetrics().horizontalAdvance(laps)
        p.setFont(ov_font(11 * s))
        text(p, 0, 0, w - 18 * s - lw, hh, "LAPS", DIM, RIGHT)
        p.fillRect(QRectF(10 * s, hh - 1 * s, w - 20 * s, 1 * s), FC_LINE)

    def _paint_body(self, p: QPainter, v, w, h, hh, fx, cols_on, amber, warn) -> None:
        s = self.scale
        # Spaltenköpfe
        cols = [(112, "PER LAP"), (196, "LAPS REMAIN"), (276, "REFUEL"), (330, "FUEL AT END")]
        cw = 84 * s * fx
        y = hh
        if cols_on:
            if y + self.COLS * s > h:
                return
            p.setFont(ov_font(9.5 * s))
            for cx, name in cols:
                text(p, cx * s * fx - cw / 2, y, cw, self.COLS * s, name, DIM, CENTER)
            y += self.COLS * s

        # Zeilen (Auswahl und Reihenfolge aus den Einstellungen)
        rh = self.ROW * s
        by_label = {r.label: r for r in v.rows}
        rows = [by_label[k] for k in self.opt("zeilen") or () if k in by_label]
        for i, r in enumerate(rows):
            if y + rh > h:
                return
            # Zeilen wie in Standings/Relative: abwechselnd ROW_A/ROW_B des Styles
            p.fillRect(
                QRectF(4 * s, y, w - 8 * s, rh - 1 * s), self.bg(ROW_A if i % 2 == 0 else ROW_B)
            )
            self._row_label(p, r.label, y, rh)
            p.setFont(ov_font(15 * s, 700))
            vals = [
                (f"{r.per_lap:.2f}" if r.per_lap and r.show_per_lap else "–", WHITE),
                (f"{r.laps_remain:.2f}" if r.laps_remain and r.show_per_lap else "–", WHITE),
                (f"+{r.refuel:.2f}" if r.refuel is not None else "–", amber),
            ]
            if r.fuel_at_end is None:
                vals.append(("–", WHITE))
            else:
                e = r.fuel_at_end
                vals.append((f"{'+' if e >= 0 else '−'}{abs(e):.2f}", GAIN if e >= 0 else warn))
            for (cx, _), (val, col) in zip(cols, vals, strict=True):
                if val == "–":
                    col = DIM
                text(p, cx * s * fx - cw / 2, y, cw, rh, val, col, CENTER)
            y += rh

        # Fußzeile: so viel beim nächsten Stopp tanken
        fh = self.FOOT * s
        if not self.opt("box") or y + fh > h:
            return
        y += 3 * s
        p.fillRect(QRectF(10 * s, y, w - 20 * s, 1 * s), FC_LINE)
        cy = y + fh / 2
        p.fillRect(QRectF(12 * s, cy - 4 * s, 8 * s, 8 * s), amber if v.fits else warn)
        p.setFont(ov_font(12 * s))
        text(p, 28 * s, y, 40 * s, fh, "BOX", DIM)
        p.setFont(ov_font(15 * s, 700))
        box = f"+{v.box:.1f} L" if v.box is not None else "–"
        text(p, 62 * s, y, 120 * s, fh, box, amber if v.fits else warn)
        # Rechts: Haken = passt in einen Stopp, sonst Ausrufezeichen (Tank zu klein)
        ok = v.box is not None and v.fits
        self._box_icon(p, w - 40 * s, cy, ok, v.box is None)

    def _row_label(self, p: QPainter, label: str, y: float, rh: float) -> None:
        """Zeilen-Kennzeichen passend zum Style, genau wie die Klassen-Köpfe der Standings:
        design_1 kleines Quadrat, design_2 Name in Farbe, design_3 senkrechter Streifen."""
        s = self.scale
        col = FC_ROWS.get(label, WHITE)
        mode = style.current.class_label
        p.setFont(ov_font(12 * s, 700))
        if mode == "square":
            p.fillRect(QRectF(10 * s, y + rh / 2 - 3.5 * s, 7 * s, 7 * s), col)
            text(p, 22 * s, y, 80 * s, rh, label, WHITE)
        elif mode == "text":
            text(p, 12 * s, y, 80 * s, rh, label, col)
        else:
            p.fillRect(QRectF(7 * s, y + 5 * s, 3 * s, rh - 11 * s), col)
            text(p, 16 * s, y, 80 * s, rh, label, WHITE)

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
    "weiss": (QColor("#f4f4f4"), QColor("#111111")),
    "fcy": (QColor("#ffd21f"), QColor("#1d1700")),
    "gelb": (QColor("#ffd21f"), QColor("#1d1700")),
    "blau": (QColor("#2f7dff"), QColor("#ffffff")),
    "sprit": (QColor("#ff8a1f"), QColor("#1f0e00")),
    "pit": (QColor("#2fd34a"), QColor("#0b1a0e")),
    "gruen": (QColor("#2fd34a"), QColor("#0b1a0e")),
}

FLAG_SAMPLES = [
    Flag("gelb", "GELB", "▲ 230 m"),
    Flag("blau", "BLAU", "HYPERCAR  ▼ 1.4 s"),
    Flag("pit", "BOX", "Stopp angefordert"),
]


FLAG_KINDS = (
    ("ziel", "Karo", "Zielflagge: du bist im Ziel"),
    ("weiss", "Weiß", "Letzte Runde (nur im Rennen)"),
    ("fcy", "Gelb ganze Strecke", "Full Course Yellow / Safety Car"),
    ("gelb", "Gelb", "Gefahr auf der Strecke, mit Abstand in Metern"),
    ("blau", "Blau", "Schnelleres Auto kommt von hinten"),
    ("sprit", "Sprit/VE knapp", "Nur noch wenige Runden Sprit oder VE"),
    ("pit", "Box angefordert", "Dein Boxenstopp ist angefordert"),
    ("gruen", "Grün", "Strecke frei (nach dem Start und nach Gelb)"),
)
FADE = {"aus": 0.0, "schnell": 0.15, "weich": 0.45}
# Beispiel-Kacheln für die Simulation im Einstellfenster (eine je Flagge)
SIM_FLAGS = {
    "ziel": Flag("ziel", "ZIEL", "P3 im Ziel"),
    "weiss": Flag("weiss", "LETZTE RUNDE", ""),
    "fcy": Flag("fcy", "FULL COURSE YELLOW", "Safety Car"),
    "gelb": Flag("gelb", "GELB", "▲ 230 m"),
    "blau": Flag("blau", "BLAU", "HYPERCAR  ▼ 1.4 s"),
    "sprit": Flag("sprit", "VE KNAPP", "1.6 Runden"),
    "pit": Flag("pit", "BOX", "Stopp angefordert"),
    "gruen": Flag("gruen", "GRÜN", "Strecke frei"),
}
# „▶ Ablauf“: eine Runde mit Gelb, Blau, Box und Zieleinlauf (je Schritt: Flaggen, Dauer in s)
SIM_SEQUENCE = (
    ({"gruen"}, 2.0),
    (set(), 1.0),
    ({"gelb"}, 2.5),
    ({"gruen"}, 1.5),
    ({"blau"}, 2.0),
    ({"blau", "pit"}, 2.0),
    ({"pit"}, 1.5),
    ({"weiss"}, 2.0),
    ({"ziel"}, 3.0),
)


class FlagsOverlay(Overlay):
    """Stapel aus Flaggen-Kacheln, nur die gerade gültigen (Rechenweg wie TinyPedal)."""

    key = "flaggen"
    title = "Flaggen"
    OPTIONS = (
        Opt(
            "richtung",
            "Stapel wächst nach",
            "choice",
            "unten",
            choices=(("unten", "unten"), ("oben", "oben")),
            hint="Oben: die unterste Kachel bleibt an ihrem Platz, neue kommen darüber.",
        ),
        Opt(
            "aussehen",
            "Aussehen",
            "choice",
            "flaeche",
            choices=(("flaeche", "Ganze Fläche"), ("streifen", "Streifen links")),
        ),
        Opt(
            "einblenden",
            "Einblenden",
            "choice",
            "schnell",
            choices=(("aus", "Aus"), ("schnell", "Schnell"), ("weich", "Weich")),
        ),
        Opt(
            "flaggen",
            "Flaggen",
            "order",
            tuple(k for k, _, _ in FLAG_KINDS),
            "Flaggen",
            FLAG_KINDS,
            note="Reihenfolge = Wichtigkeit im Stapel (links = ganz oben). In die Ablage ziehen = Flagge nie zeigen.",
        ),
        Opt(
            "gelb_vor",
            "Gelb zeigen ab",
            "int",
            500,
            "Flaggen",
            lo=50,
            hi=2000,
            step=50,
            suffix=" m vor dir",
            group="Je Flagge",
        ),
        Opt(
            "gelb_hinter",
            "Gelb zeigen bis",
            "int",
            50,
            "Flaggen",
            lo=0,
            hi=1000,
            step=10,
            suffix=" m hinter dir",
            group="Je Flagge",
        ),
        Opt("gelb_rennen", "Gelb nur im Rennen", "bool", False, "Flaggen", group="Je Flagge"),
        Opt("blau_rennen", "Blau nur im Rennen", "bool", False, "Flaggen", group="Je Flagge"),
        Opt(
            "sprit_runden",
            "Sprit/VE knapp ab",
            "float",
            2.0,
            "Flaggen",
            lo=0.5,
            hi=5,
            step=0.5,
            suffix=" Runden",
            group="Je Flagge",
        ),
        Opt(
            "gruen_sek",
            "Grün nach Gelb noch",
            "int",
            5,
            "Flaggen",
            lo=0,
            hi=30,
            suffix=" s",
            group="Je Flagge",
        ),
        *common_look("Allgemein", bright=False),
    )

    W, H, GAP = 260, 40, 6
    can_stretch_h = False  # Höhe ergibt sich aus der Zahl der Flaggen

    def __init__(self, scale: float = 1.0) -> None:
        self.logic = FlagState()
        self.flags: list[Flag] = []
        self._born: dict[str, float] = {}  # seit wann eine Flagge zu sehen ist (Einblenden)
        self._fade_timer = None
        super().__init__(scale)

    def apply_opts(self) -> None:
        lg = self.logic
        lg.yellow_ahead = float(self.opt("gelb_vor"))
        lg.yellow_behind = float(self.opt("gelb_hinter"))
        lg.low_laps = float(self.opt("sprit_runden"))
        lg.green_after_yellow = float(self.opt("gruen_sek"))
        lg.yellow_race_only = bool(self.opt("gelb_rennen"))
        lg.blue_race_only = bool(self.opt("blau_rennen"))

    def on_data(self) -> None:
        if self.state is None:
            self.flags = []
            return
        order = list(self.opt("flaggen") or ())
        flags = [f for f in self.logic.update(self.state, self.tracker) if f.kind in order]
        flags.sort(key=lambda f: order.index(f.kind))
        self.flags = flags

    show_samples = False  # Vorschau im Einstellfenster: immer Beispiel-Kacheln zeigen
    sim: set[str] | None = None  # Simulation im Einstellfenster: genau diese Flaggen zeigen

    def _shown(self) -> list[Flag]:
        if self.sim is not None:
            order = list(self.opt("flaggen") or ())
            return [SIM_FLAGS[k] for k in order if k in self.sim and k in SIM_FLAGS]
        # Im Verschiebe-Modus Beispiel-Kacheln, damit man Platz und Größe sieht
        if self.flags:
            return self.flags
        if self.locked and not self.show_samples:
            return []
        order = list(self.opt("flaggen") or ())
        return [f for f in FLAG_SAMPLES if f.kind in order]

    def _slots(self) -> int:
        n = max(1, len(self._shown()))
        if self.opt("richtung") == "oben":
            # Feste Höhe für alle möglichen Flaggen: der Stapel wächst nach oben, die
            # unterste Kachel bleibt stehen (leere Fläche ist durchsichtig und durchklickbar)
            n = max(n, min(4, len(self.opt("flaggen") or ()) or 1))
        return n

    def preferred_size(self) -> tuple[float, float]:
        n = self._slots()
        return self.W * self.scale, (n * (self.H + self.GAP) - self.GAP) * self.scale

    def paint_placeholder(self, p: QPainter) -> None:
        if not self.locked:
            self.paint_overlay(p)

    def _alpha(self, kind: str) -> float:
        import time

        dur = FADE.get(self.opt("einblenden"), 0.0)
        now = time.monotonic()
        born = self._born.setdefault(kind, now)
        if dur <= 0:
            return 1.0
        a = min(1.0, (now - born) / dur)
        if a < 1.0:
            from PySide6.QtCore import QTimer

            QTimer.singleShot(16, self.update)
        return a

    def paint_overlay(self, p: QPainter) -> None:
        s = self.scale
        w, h, gap = self.width(), self.H * s, self.GAP * s
        shown = self._shown()
        for k in [k for k in self._born if k not in {f.kind for f in shown}]:
            del self._born[k]
        up = self.opt("richtung") == "oben"
        y = self.height() - h if up else 0.0
        strip = self.opt("aussehen") == "streifen"
        for f in shown:
            bg, fg = FLAG_COLORS.get(f.kind, (DIM, WHITE))
            p.setOpacity(self._alpha(f.kind))
            path = QPainterPath()
            path.addRoundedRect(QRectF(0, y, w, h), 5 * s, 5 * s)
            p.save()
            p.setClipPath(path)
            ic = 42 * s
            if strip:
                # Dunkle Kachel, nur links ein Streifen in der Flaggenfarbe
                p.fillRect(QRectF(0, y, w, h), self.bg(PANEL_BG, ""))
                p.fillRect(QRectF(0, y, ic, h), bg)
                ink = WHITE
            else:
                fill = QColor(bg)
                fill.setAlpha(int(255 * self.opt("deckkraft") / 100))
                p.fillRect(QRectF(0, y, w, h), fill)
                ink = fg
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
            text(p, ic + 10 * s, y, w, h, f.name, ink)
            p.setFont(ov_font(15 * s, 600))
            text(p, ic, y, w - ic - 11 * s, h, f.info, ink, RIGHT)
            p.restore()
            p.setOpacity(1.0)
            y += -(h + gap) if up else h + gap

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
    Alternativ eigene Grenzen (kalt/passt/warm/heiß) wie im Entwurf.
    """

    key = "reifen"
    title = "Reifen"
    needs_driver = True  # beim Zuschauen ausgeblendet: LMU liefert die Werte dann nicht
    OPTIONS = (
        Opt(
            "ansicht",
            "Ansicht",
            "choice",
            "normal",
            choices=(("normal", "Normal (ausführlich)"), ("kompakt", "Kompakt")),
        ),
        Opt(
            "faerben",
            "Reifen färben nach",
            "choice",
            "temperatur",
            choices=(("temperatur", "Temperatur"), ("abnutzung", "Abnutzung")),
            hint="Gilt für die Kacheln in der kompakten Ansicht.",
        ),
        Opt(
            "temp_quelle",
            "Temperatur",
            "choice",
            "lauf",
            choices=(("lauf", "Lauffläche"), ("kern", "Kern (innere Schicht)")),
        ),
        Opt("einheit", "Einheiten", "choice", "c", choices=(("c", "°C · kPa"), ("f", "°F · psi"))),
        Opt("ring", "Abnutzung (Ring)", "bool", True, "Inhalt", group="Normal"),
        Opt("zonen", "Innen · Mitte · Außen", "bool", True, "Inhalt", group="Normal"),
        Opt("druck", "Reifendruck", "bool", True, "Inhalt", group="Normal"),
        Opt("bremse", "Bremstemperatur", "bool", True, "Inhalt", group="Normal"),
        Opt("mischung", "Mischung", "bool", True, "Inhalt", group="Normal"),
        Opt("k_abnutzung", "Abnutzung %", "bool", True, "Inhalt", group="Kompakt"),
        Opt("k_temp", "Temperatur", "bool", True, "Inhalt", group="Kompakt"),
        Opt("k_umriss", "Auto-Umriss", "bool", True, "Inhalt", group="Kompakt"),
        Opt("k_wasser_oel", "Wasser & Öl", "bool", False, "Inhalt", group="Kompakt"),
        Opt(
            "farbmodus",
            "Farben",
            "choice",
            "mischung",
            "Farben & Bereiche",
            (("mischung", "je Mischung (wie TinyPedal)"), ("grenzen", "eigene Grenzen (unten)")),
        ),
        Opt(
            "kalt_unter", "Kalt unter", "int", 70, "Farben & Bereiche", lo=20, hi=150, suffix=" °C"
        ),
        Opt(
            "heiss_ueber", "Heiß über", "int", 100, "Farben & Bereiche", lo=40, hi=200, suffix=" °C"
        ),
        Opt(
            "abgefahren_unter",
            "Abgefahren unter",
            "int",
            30,
            "Farben & Bereiche",
            lo=0,
            hi=90,
            suffix=" %",
        ),
        Opt("farbe_kalt", "Kalt", "color", "#3a78d6", "Farben & Bereiche"),
        Opt("farbe_ok", "Passt", "color", "#3aa65a", "Farben & Bereiche"),
        Opt("farbe_warm", "Warm", "color", "#e8c547", "Farben & Bereiche"),
        Opt("farbe_heiss", "Heiß / abgefahren", "color", "#d64a3a", "Farben & Bereiche"),
        *common_look(),
    )

    def preferred_size(self) -> tuple[float, float]:
        if self.opt("ansicht") == "kompakt":
            extra = 24 if self.opt("k_wasser_oel") else 0
            return 210 * self.scale, (150 + extra) * self.scale
        return 340 * self.scale, 216 * self.scale

    def min_size(self) -> tuple[float, float]:
        if self.opt("ansicht") == "kompakt":
            return 120 * self.scale, 80 * self.scale
        return 200 * self.scale, 110 * self.scale

    # -- Einheiten und Farben --

    def _t(self, c: float) -> str:
        if self.opt("einheit") == "f":
            return f"{c * 9 / 5 + 32:.0f}°"
        return f"{c:.0f}°"

    def _press(self, kpa: float) -> str:
        if self.opt("einheit") == "f":
            return f"{kpa * 0.1450377:.1f} psi"
        return f"{kpa:.0f} kPa"

    def _tcol(self, ctype: int, t: float) -> QColor:
        if self.opt("farbmodus") != "grenzen":
            return QColor(tyre_color(ctype, t))
        lo, hi = self.opt("kalt_unter"), self.opt("heiss_ueber")
        if t < lo:
            return QColor(self.opt("farbe_kalt"))
        if t > hi:
            return QColor(self.opt("farbe_heiss"))
        if t > hi - 10:
            return QColor(self.opt("farbe_warm"))
        return QColor(self.opt("farbe_ok"))

    def _wcol(self, wear: float) -> QColor:
        if self.opt("farbmodus") != "grenzen":
            return GAIN if wear > 0.5 else (YELLOW if wear > 0.25 else RED)
        lim = self.opt("abgefahren_unter") / 100
        if wear < lim:
            return QColor(self.opt("farbe_heiss"))
        if wear < min(1.0, lim * 2):
            return QColor(self.opt("farbe_warm"))
        return QColor(self.opt("farbe_ok"))

    def _temp(self, pl, i: int) -> float:
        """Temperatur eines Reifens: Mittel der Lauffläche oder innere Schicht."""
        if self.opt("temp_quelle") == "kern" and i < len(pl.tyre_inner):
            v = pl.tyre_inner[i]
            if v == v:
                return v
        ico = pl.tyre_temp_ico[i][:3]
        return sum(ico) / max(1, len(ico))

    def paint_overlay(self, p: QPainter) -> None:
        pl = self.state.player if self.state else None
        if pl is None or len(pl.tyre_temp_ico) < 4:
            return
        if self.opt("ansicht") == "kompakt":
            self._paint_compact(p, pl)
            return
        s = self.scale
        w, h = self.width(), self.height()
        pad = 5 * s
        tw, th = (w - 3 * pad) / 2, (h - 3 * pad) / 2
        for i in range(4):
            x = pad + (i % 2) * (tw + pad)
            y = pad + (i // 2) * (th + pad)
            self._tyre(p, i, pl, x, y, tw, th)

    def _paint_compact(self, p: QPainter, pl) -> None:
        """Vier farbige Reifen mit Temperatur und Abnutzung, auf Wunsch um ein Auto herum."""
        s = self.scale
        w, h = self.width(), self.height()
        foot = 24 * s if self.opt("k_wasser_oel") else 0.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.bg(PANEL_BG))
        p.drawRoundedRect(QRectF(0, 0, w, h), 6 * s, 6 * s)
        pad = 8 * s
        car_w = w * 0.28 if self.opt("k_umriss") else 6 * s
        tw = (w - 2 * pad - car_w) / 2
        th = (h - foot - 3 * pad) / 2
        if self.opt("k_umriss"):
            cx = w / 2
            body = QRectF(cx - car_w * 0.38, pad, car_w * 0.76, h - foot - 2 * pad)
            p.setPen(QPen(QColor(255, 255, 255, 90), 1.5 * s))
            p.setBrush(QColor(255, 255, 255, 18))
            p.drawRoundedRect(body, car_w * 0.3, car_w * 0.3)
            p.drawLine(
                QPointF(body.left(), body.top() + body.height() * 0.35),
                QPointF(body.right(), body.top() + body.height() * 0.35),
            )
        for i in range(4):
            x = pad + (i % 2) * (tw + car_w)
            y = pad + (i // 2) * (th + pad)
            ctype = pl.tyre_compound_type[i] if i < len(pl.tyre_compound_type) else 0
            t = self._temp(pl, i)
            wear = pl.tyre_wear[i] if i < len(pl.tyre_wear) else 1.0
            col = self._wcol(wear) if self.opt("faerben") == "abnutzung" else self._tcol(ctype, t)
            r = QRectF(x, y, tw, th)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(r, 5 * s, 5 * s)
            ink = ink_on(col)
            lines = []
            if self.opt("k_temp"):
                lines.append((self._t(t), min(20 * s, th * 0.42)))
            if self.opt("k_abnutzung"):
                lines.append((f"{wear * 100:.0f}%", min(13 * s, th * 0.3)))
            if not lines:
                continue
            total = sum(sz for _, sz in lines) * 1.15
            ty = y + (th - total) / 2
            for txt, sz in lines:
                p.setFont(ov_font(sz, 700))
                text(p, x, ty, tw, sz * 1.15, txt, ink, CENTER)
                ty += sz * 1.15
        if foot:
            parts = []
            if pl.water_temp:
                parts.append(f"Wasser {self._t(pl.water_temp)}")
            if pl.oil_temp:
                parts.append(f"Öl {self._t(pl.oil_temp)}")
            p.setFont(ov_font(12 * s, 700))
            text(p, 0, h - foot - 2 * s, w, foot, "   ".join(parts) or "–", WHITE, CENTER)

    def _tyre(self, p: QPainter, i: int, pl, x: float, y: float, tw: float, th: float) -> None:
        s = self.scale
        ctype = pl.tyre_compound_type[i] if i < len(pl.tyre_compound_type) else 0
        path = QPainterPath()
        path.addRoundedRect(QRectF(x, y, tw, th), 5 * s, 5 * s)
        p.fillPath(path, self.bg(PANEL_BG))

        # Oben: drei Streifen Lauffläche (links / Mitte / rechts), Farbe nach Mischung
        m = 5 * s
        ico = pl.tyre_temp_ico[i]
        body_y = y + m
        if self.opt("zonen"):
            sh = min(24 * s, th * 0.3)
            sw = (tw - 2 * m) / 3
            p.setFont(ov_font(min(13 * s, sh * 0.62), 700))
            for k, t in enumerate(ico[:3]):
                r = QRectF(x + m + k * sw, y + m, sw - 1 * s, sh)
                col = self._tcol(ctype, t)
                p.fillRect(r, col)
                text(p, r.x(), r.y(), r.width(), r.height(), self._t(t), ink_on(col), CENTER)
            body_y = y + m + sh + 4 * s
        foot_on = self.opt("druck") or self.opt("bremse")
        foot_h = 18 * s if foot_on and th >= 90 * s else 0.0  # nur, wenn genug Höhe da ist
        body_h = y + th - m - foot_h - body_y
        if body_h <= 4 * s:
            return

        # Links: Ring = Rest-Gummi, Mitte = Mischung (nur wenn breit genug)
        ring = self.opt("ring") and tw >= 120 * s and body_h >= 28 * s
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
            pen.setColor(self._wcol(wear))
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            p.setPen(pen)
            p.drawArc(box, 90 * 16, int(-360 * 16 * max(0.0, min(1.0, wear))))
            if self.opt("mischung"):
                p.setFont(ov_font(rr * 0.8, 700))
                sym = COMPOUND_SYMBOL.get(ctype, "?")
                col = QColor(COMPOUND_COLOR.get(ctype, "#AAA"))
                text(p, box.x(), box.y(), box.width(), box.height(), sym, col, CENTER)
            tx = cx + rr + 8 * s
        elif self.opt("mischung"):
            p.setFont(ov_font(min(16 * s, body_h * 0.4), 700))
            sym = COMPOUND_SYMBOL.get(ctype, "?")
            col = QColor(COMPOUND_COLOR.get(ctype, "#AAA"))
            text(p, x + tw - m - 30 * s, body_y, 30 * s, body_h * 0.6, sym, col, RIGHT)

        # Rechts: Temperatur groß, darunter innere Schicht und Abnutzung
        avg = self._temp(pl, i)
        big = min(24 * s, body_h * 0.55)
        p.setFont(ov_font(big, 700))
        text(p, tx, body_y, x + tw - m - tx, body_h * 0.6, self._t(avg), self._tcol(ctype, avg))
        if body_h >= 34 * s:
            inner = pl.tyre_inner[i] if i < len(pl.tyre_inner) else float("nan")
            wear = pl.tyre_wear[i] if i < len(pl.tyre_wear) else None
            p.setFont(ov_font(11 * s))
            parts = []
            if inner == inner and self.opt("temp_quelle") != "kern":
                parts.append(f"innen {self._t(inner)}")
            elif self.opt("temp_quelle") == "kern":
                parts.append(f"außen {self._t(sum(ico[:3]) / max(1, len(ico[:3])))}")
            if wear is not None:
                parts.append(f"{wear * 100:.0f}%")
            text(
                p, tx, body_y + body_h * 0.58, x + tw - m - tx, body_h * 0.42, "  ".join(parts), DIM
            )

        if foot_h:
            fy = y + th - m - foot_h
            p.setFont(ov_font(11 * s))
            if self.opt("druck") and i < len(pl.tyre_pressure):
                text(p, x + m, fy, tw, foot_h, self._press(pl.tyre_pressure[i]), WHITE)
            if self.opt("bremse") and i < len(pl.brake_temp):
                bt = pl.brake_temp[i]
                text(
                    p,
                    x,
                    fy,
                    tw - m,
                    foot_h,
                    f"Bremse {self._t(bt)}",
                    QColor(brake_color(bt)),
                    RIGHT,
                )


# --- Wetter -------------------------------------------------------------------


def _icon_cloud(p: QPainter, cx: float, cy: float, r: float, col: QColor) -> None:
    p.setPen(QPen(col, max(1.0, r * 0.18)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    path.addEllipse(QPointF(cx - r * 0.45, cy + r * 0.15), r * 0.45, r * 0.45)
    path.addEllipse(QPointF(cx + r * 0.1, cy - r * 0.15), r * 0.6, r * 0.6)
    path.addEllipse(QPointF(cx + r * 0.6, cy + r * 0.2), r * 0.4, r * 0.4)
    p.drawPath(path.simplified())


def _icon_thermo(p: QPainter, cx: float, cy: float, r: float, col: QColor) -> None:
    p.setPen(QPen(col, max(1.0, r * 0.22), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(cx, cy - r * 0.9), QPointF(cx, cy + r * 0.3))
    p.setBrush(col)
    p.drawEllipse(QPointF(cx, cy + r * 0.55), r * 0.32, r * 0.32)


def _icon_drop(p: QPainter, cx: float, cy: float, r: float, col: QColor) -> None:
    path = QPainterPath(QPointF(cx, cy - r * 0.9))
    path.cubicTo(cx + r * 0.2, cy - r * 0.4, cx + r * 0.6, cy, cx + r * 0.6, cy + r * 0.3)
    path.arcTo(QRectF(cx - r * 0.6, cy - r * 0.3, r * 1.2, r * 1.2), 0, -180)
    path.cubicTo(cx - r * 0.6, cy, cx - r * 0.2, cy - r * 0.4, cx, cy - r * 0.9)
    p.setPen(QPen(col, max(1.0, r * 0.18)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)


def _icon_track(p: QPainter, cx: float, cy: float, r: float, col: QColor) -> None:
    p.setPen(QPen(col, max(1.0, r * 0.18)))
    for k in (-0.45, 0.0, 0.45):
        p.drawLine(QPointF(cx - r * 0.6, cy + k * r), QPointF(cx + r * 0.6, cy + k * r))


WEATHER_ITEMS = (
    ("himmel", "Himmel", "Bewölkung oder Regen in Worten"),
    ("grip", "Grip", "Gummi auf der Strecke"),
    ("luft", "Luft", "Lufttemperatur"),
    ("strecke", "Strecke", "Streckentemperatur"),
    ("feuchte", "Feuchte", "Luftfeuchte (nur iRacing)"),
    ("naesse", "Nässe", "Nässe der Strecke in Prozent"),
    ("wind", "Wind", "Windstärke mit Kompass (nur iRacing)"),
)


class WeatherOverlay(Overlay):
    """Wetter nach Roberts Stream-Bild (29.11.2026): oben Himmel und Grip, darunter
    Temperaturen und Feuchte, rechts ein Kompass mit Wind.

    Datenquellen wie TinyPedal (``widget/weather.py``, ``wind_direction.py``): LMU Himmel aus
    ``mCloudCoverage``/``mRaining`` und Grip aus ``mTrackGripLevel``; Wind und Luftfeuchte gibt
    es nur in iRacing (``WindVel``, ``WindDir``, ``RelativeHumidity``), dort Grip aus dem
    Gummi-Zustand der Session. Die Vorhersage aus dem Entwurf kommt später.
    """

    key = "wetter"
    title = "Wetter"
    default_on = False
    OPTIONS = (
        Opt(
            "bausteine",
            "Inhalt",
            "order",
            tuple(k for k, _, _ in WEATHER_ITEMS),
            "Inhalt",
            WEATHER_ITEMS,
            note="Bausteine mit der Maus ziehen: in die Ablage = ausblenden. Doppelklick schaltet "
            "ein/aus. Was das Spiel nicht liefert, bleibt einfach weg.",
        ),
        Opt(
            "einheit",
            "Einheiten",
            "choice",
            "metrisch",
            choices=(("metrisch", "°C · km/h"), ("us", "°F · mph")),
        ),
        Opt("farbe_symbole", "Farbe Symbole", "color", None, hint="Leer = gedämpftes Weiß."),
        *common_look(),
    )

    def preferred_size(self) -> tuple[float, float]:
        return 400 * self.scale, 92 * self.scale

    def min_size(self) -> tuple[float, float]:
        return 260 * self.scale, 70 * self.scale

    def _t(self, c: float) -> str:
        if self.opt("einheit") == "us":
            return f"{c * 9 / 5 + 32:.0f}°F"
        return f"{c:.0f}°C"

    def paint_overlay(self, p: QPainter) -> None:
        st = self.state
        s = self.scale
        w, h = self.width(), self.height()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.bg(PANEL_BG))
        p.drawRoundedRect(QRectF(0, 0, w, h), 6 * s, 6 * s)
        on = list(self.opt("bausteine") or ())
        icol = self.col("farbe_symbole", QColor(220, 224, 230, 200))
        fs = 13 * s
        pad = 12 * s
        top_h = 26 * s
        # Oben: Himmel links, Grip rechts
        if "himmel" in on and st.sky is not None and 0 <= st.sky < len(SKY_NAMES):
            _icon_cloud(p, pad + 7 * s, top_h / 2 + 1 * s, 8 * s, icol)
            p.setFont(ov_font(fs, 700))
            text(p, pad + 22 * s, 0, w / 2, top_h, SKY_NAMES[st.sky], WHITE)
        if "grip" in on and st.grip in GRIP_NAMES:
            p.setFont(ov_font(fs * 0.85, 700))
            label = "GRIP "
            fm = QFontMetricsF(p.font())
            p.setFont(ov_font(fs, 700))
            val = GRIP_NAMES[st.grip].upper()
            vw = QFontMetricsF(p.font()).horizontalAdvance(val)
            text(p, w - pad - vw, 0, vw + 2, top_h, val, WHITE)
            p.setFont(ov_font(fs * 0.85, 700))
            text(p, w - pad - vw - fm.horizontalAdvance(label), 0, 60 * s, top_h, label, DIM)
        p.fillRect(QRectF(pad, top_h, w - 2 * pad, max(1.0, s)), QColor(255, 255, 255, 25))
        # Rechts: Kompass mit Wind
        wind = "wind" in on and st.wind_speed is not None
        comp_w = 92 * s if wind else 0.0
        body_y = top_h + 4 * s
        body_h = h - body_y - 4 * s
        if wind:
            import math

            cr = min(body_h / 2 - 2 * s, 20 * s)
            cx = w - pad - comp_w + cr + 2 * s
            cy = body_y + body_h / 2
            p.setPen(QPen(QColor(255, 255, 255, 90), 1.3 * s))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), cr, cr)
            p.setPen(QPen(WHITE, 1.6 * s))
            p.drawLine(QPointF(cx, cy - cr - 3 * s), QPointF(cx, cy - cr + 2 * s))  # Norden
            if st.wind_dir is not None:
                # Pfeil zeigt, wohin der Wind weht (kommt aus wind_dir)
                a = st.wind_dir + math.pi
                dx, dy = math.sin(a), -math.cos(a)
                tip = QPointF(cx + dx * cr * 0.7, cy + dy * cr * 0.7)
                back = QPointF(cx - dx * cr * 0.45, cy - dy * cr * 0.45)
                side = QPointF(-dy * cr * 0.3, dx * cr * 0.3)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(WHITE)
                p.drawPolygon(
                    QPolygonF([tip, back + side, cy_mid(cx, cy, dx, dy, cr), back - side])
                )
            mph = self.opt("einheit") == "us"
            v = st.wind_speed * (2.23694 if mph else 3.6)
            p.setFont(ov_font(fs * 1.15, 700))
            tx = cx + cr + 8 * s
            text(p, tx, cy - 16 * s, 60 * s, 18 * s, f"{v:.0f}", WHITE)
            p.setFont(ov_font(fs * 0.7, 700))
            nw = QFontMetricsF(ov_font(fs * 1.15, 700)).horizontalAdvance(f"{v:.0f} ")
            text(p, tx + nw, cy - 15 * s, 40 * s, 18 * s, "MPH" if mph else "KM/H", DIM)
            if st.wind_dir is not None:
                text(p, tx, cy + 1 * s, 40 * s, 14 * s, compass(st.wind_dir), DIM)
        # Mitte: Werte in zwei Spalten, zwei Zeilen
        cells = []
        if "luft" in on and st.air_temp is not None:
            cells.append((_icon_thermo, self._t(st.air_temp), "LUFT"))
        if "strecke" in on and st.track_temp is not None:
            cells.append((_icon_track, self._t(st.track_temp), "STRECKE"))
        if "feuchte" in on and st.humidity is not None:
            cells.append((_icon_drop, f"{st.humidity * 100:.0f} %", "FEUCHTE"))
        if "naesse" in on and st.wetness is not None:
            cells.append((_icon_drop, f"{st.wetness * 100:.0f} %", "NÄSSE"))
        if not cells:
            return
        rows = 2 if len(cells) > 1 else 1
        ncol = (len(cells) + rows - 1) // rows
        avail = w - 2 * pad - comp_w
        cw = avail / max(1, ncol)
        lh = body_h / rows
        for n, (icon, val, lab) in enumerate(cells):
            col_i, row_i = n // rows, n % rows
            x = pad + col_i * cw
            y = body_y + row_i * lh
            icon(p, x + 6 * s, y + lh / 2, 7 * s, icol)
            p.setFont(ov_font(fs * 1.05, 700))
            vw = QFontMetricsF(p.font()).horizontalAdvance(val)
            text(p, x + 18 * s, y, cw, lh, val, WHITE)
            p.setFont(ov_font(fs * 0.7, 700))
            text(p, x + 22 * s + vw, y + 1 * s, cw, lh, lab, DIM)


def cy_mid(cx: float, cy: float, dx: float, dy: float, r: float) -> QPointF:
    """Kerbe hinten in der Pfeilspitze des Kompasses."""
    return QPointF(cx - dx * r * 0.2, cy - dy * r * 0.2)


# --- Sektoren -----------------------------------------------------------------


class SectorsOverlay(Overlay):
    """Sektorzeiten gegen eine Vergleichsrunde, nach Roberts Stream-Bild („VS SESSION BEST
    LAP“): die zuletzt gefahrenen Sektoren untereinander (neuester oben), daneben der
    Unterschied, unten Letzte / Beste / Optimale Runde.

    Wie TinyPedal ``widget/sectors.py`` (Sektorzeit und Abstand zur Bestrunde), aber mit so
    vielen Sektoren, wie das Spiel meldet (iRacing oft mehr als drei) und als Liste wie in
    der Vorlage. Rechnung in ``core/sectors.py``.
    """

    key = "sektoren"
    title = "Sektoren"
    fast = True
    needs_driver = True
    default_on = False
    OPTIONS = (
        Opt(
            "vergleich",
            "Vergleich mit",
            "choice",
            "field",
            choices=(
                ("field", "Beste Runde der Session (deine Klasse)"),
                ("best", "Eigene Bestzeit"),
                ("optimal", "Optimale Runde"),
            ),
            hint="Beste Runde der Session: die schnellste Runde deiner Klasse, seit Boxenfunk "
            "läuft. Optimal: deine besten Sektoren zusammengesetzt.",
        ),
        Opt(
            "zeilen",
            "Sektoren in der Liste",
            "int",
            7,
            lo=2,
            hi=12,
            suffix=" Zeilen",
        ),
        Opt("titel", "Überschrift", "bool", True, "Inhalt"),
        Opt("runden", "Letzte / Beste / Optimal", "bool", True, "Inhalt"),
        Opt("farbe_titel", "Farbe Beschriftung", "color", "#f0c419", "Inhalt"),
        Opt("farbe_schneller", "Schneller", "color", None, "Inhalt", hint="Leer = Style."),
        Opt("farbe_langsamer", "Langsamer", "color", None, "Inhalt", hint="Leer = Style."),
        *common_look(),
    )
    TITLES = {
        "field": "GEGEN BESTE RUNDE DER SESSION",
        "best": "GEGEN EIGENE BESTZEIT",
        "optimal": "GEGEN OPTIMALE RUNDE",
    }

    def __init__(self, scale: float = 1.0) -> None:
        self.trace = DeltaTrace()
        self.field = FieldBest()
        self.log = SectorLog()
        super().__init__(scale)

    @property
    def rh(self) -> float:
        return 19 * self.scale

    def _n_rows(self) -> int:
        return int(self.opt("zeilen") or 7)

    def preferred_size(self) -> tuple[float, float]:
        h = self._n_rows() * self.rh + 16 * self.scale
        if self.opt("titel"):
            h += self.rh * 1.2
        if self.opt("runden"):
            h += 3 * self.rh + 10 * self.scale
        return 230 * self.scale, h

    def min_size(self) -> tuple[float, float]:
        return 180 * self.scale, self.preferred_size()[1]

    can_stretch_h = False

    def edges(self) -> list[float]:
        st = self.state
        return sector_edges(st.sector_starts, st.track_length, self.trace.sector_bounds())

    def on_data(self) -> None:
        st = self.state
        pl = st.player if st else None
        me = st.player_car() if st else None
        if pl is None or me is None:
            return
        tr = self.trace
        tr.track_length = st.track_length
        tr.note_sector(me.sector, me.lap_dist)
        if self.opt("vergleich") == "field":
            self.field.update(st)
            tr.set_field(self.field.trace, self.field.time)
        prev_raw, prev_lap = tr.raw, tr.lap_no
        tr.update(
            me.laps,
            me.lap_dist,
            pl.lap_time_current,
            pl.speed_kmh / 3.6,
            pl.input_time,
            me.in_pits,
            me.last_lap,
        )
        if tr.lap_no is not None and prev_lap is not None and tr.lap_no < prev_lap:
            self.log.reset()
        edges = self.edges()
        if prev_lap is not None and tr.lap_no != prev_lap and me.last_lap:
            self.log.finished(prev_lap, prev_raw, edges, me.last_lap)
        if tr.recording and tr.lap_no is not None:
            self.log.running(tr.lap_no, tr.raw, edges)

    def _ref(self) -> tuple[list, float | None]:
        mode = self.opt("vergleich")
        return self.trace.ref("session" if mode == "best" else mode)

    def paint_overlay(self, p: QPainter) -> None:
        s, rh = self.scale, self.rh
        w, h = self.width(), self.height()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.bg(PANEL_BG))
        p.drawRoundedRect(QRectF(0, 0, w, h), 6 * s, 6 * s)
        lab_c = self.col("farbe_titel", YELLOW)
        fast_c = self.col("farbe_schneller", GAIN)
        slow_c = self.col("farbe_langsamer", LOSS)
        pad = 10 * s
        y = 8 * s
        fs = 12.5 * s
        if self.opt("titel"):
            p.setFont(ov_font(fs * 0.85, 800))
            text(p, pad, y, w - 2 * pad, rh, self.TITLES.get(self.opt("vergleich"), ""), lab_c)
            y += rh * 1.2
        ref, ref_time = self._ref()
        edges = self.edges()
        ref_secs = split(ref, edges, ref_time) if ref else []
        c_time = w * 0.50
        c_diff = w - pad
        dash = "-.---"

        def row(label: str, val: str, diff: float | None, val_col: QColor = WHITE) -> None:
            p.setFont(ov_font(fs, 700))
            text(p, pad, y, w, rh, label, lab_c)
            p.setFont(ov_font(fs, 700))
            text(p, 0, y, c_time + 24 * s, rh, val, val_col if val != dash else DIM, RIGHT)
            if diff is None:
                text(p, 0, y, c_diff, rh, dash, DIM, RIGHT)
            else:
                col = fast_c if diff < 0 else slow_c if diff > 0 else WHITE
                text(p, 0, y, c_diff, rh, f"{diff:+.3f}".replace("-", "−"), col, RIGHT)

        hist = list(self.log.history)[: self._n_rows()]
        for k in range(self._n_rows()):
            if k < len(hist):
                e = hist[k]
                r = ref_secs[e.sector - 1] if e.sector - 1 < len(ref_secs) else None
                row(f"Sektor {e.sector}:", f"{e.time:.3f}", None if r is None else e.time - r)
            else:
                n = k + 1 if k < len(edges) + 1 else None
                row(f"Sektor {n}:" if n else "", dash, None)
            y += rh
        if not self.opt("runden"):
            return
        y += 4 * s
        p.fillRect(QRectF(pad, y, w - 2 * pad, max(1.0, s)), QColor(255, 255, 255, 30))
        y += 6 * s
        me = self.state.player_car()
        last = me.last_lap if me else None
        best = me.best_lap if me else None
        opt_t = self.trace.optimal_time
        for label, val in (("Letzte:", last), ("Beste:", best), ("Optimal:", opt_t)):
            diff = val - ref_time if val and ref_time and label == "Letzte:" else None
            row(label, fmt_lap(val) if val else dash, diff)
            y += rh


ALL_OVERLAYS = (
    StandingsOverlay,
    RelativeOverlay,
    DeltaOverlay,
    InputsOverlay,
    EnergyOverlay,
    FuelCalcOverlay,
    FlagsOverlay,
    TyresOverlay,
    WeatherOverlay,
    SectorsOverlay,
)
