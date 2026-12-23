"""Styles: Farben, Schrift und Formen für alle Overlays, umschaltbar.

Vier Styles, jeder mit eigenem Charakter (die Schlüssel ``design_1`` … stehen in den
Einstellungen der Nutzer und bleiben deshalb):

- Langstrecke (design_1): fast schwarz, Klassenfarbe läuft von links in die Zeilen (RACE.-Bilder)
- Türkis (design_2): durchsichtig wie Glas, Grün-Türkis, runde Formen (design_2-Vorlage)
- Boxenfunk (design_3): Nachtblau mit Blau und Bernstein, passend zum Programmfenster
- Stream (design_4): schwarz mit heller Platz-Spalte, eckig (Roberts Stream-Bild)

Wie TinyPedal: Dort hat jedes Widget eigene Farbeinstellungen (``font_color_*``,
``bkg_color_*`` in den Widget-Einstellungen), Klassenfarben stehen gesammelt in
``classes.json``, und „Global Font Override“ setzt eine Schrift für alle Widgets auf einmal.
Einen fertigen Style-Umschalter hat TinyPedal nicht. Boxenfunk bündelt deshalb genau diese
Werte (Farben je Rolle, Klassenfarben, Schrift) zu einem Style, der für alle Widgets gilt.

Regeln, damit alle Widgets zusammenpassen:

- Farben kommen nur über Rollen aus ``overlay.base`` (``PANEL_BG``, ``ACCENT`` …), nie fest im
  Widget. Kästen, Balken und kleine Felder zeichnen ``base.panel``, ``base.bar``, ``base.chip``.
- Grün = besser, Rot = schlechter oder reicht nicht, Lila = Bestzeit, ``ACCENT`` = Achtung.

Umsetzung: Die Farben in ``overlay.base`` sind QColor-Objekte, die alle Widgets teilen.
``apply_style`` färbt sie an Ort und Stelle um, so zeichnet jedes Widget beim nächsten Bild
im neuen Style, ohne dass sich der Zeichen-Code ändern muss.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QColor

from boxenfunk.overlay import base

DEFAULT = "design_3"


@dataclass(frozen=True)
class Style:
    key: str
    name: str
    hint: str
    font: str  # Dateiname-Stamm in overlay/fonts: "Exo2", "Roboto", "Inter"
    colors: dict[str, str]  # Rolle in overlay.base -> Farbe (#rrggbb oder #rrggbbaa)
    classes: dict[str, str]  # Klasse (klein) -> Farbe
    drivers: tuple[str, str, str, str]  # Fahrerfarben in der Strategie
    # Positionszahl: plain | filled (Feld in Klassenfarbe) | class (Zahl) | strip (helle Spalte)
    pos: str = "plain"
    class_label: str = "pill"  # Klassen-Kopf: pill+Linie | square (Quadrat+Text) | text
    wash: float = 0.0  # Klassenfarbe läuft von links in die Zeilen (Stärke 0 bis 1)
    rel_stripe: bool = False  # Relative: Klassenfarbe als Streifen am linken Rand
    me_outline: str | None = None  # eigene Zeile mit dünnem Rahmen in dieser Farbe
    me_fade: float = 1.0  # eigene Zeile: Deckkraft am rechten Ende (1 = überall gleich)
    # Formen (overlay.base.Form)
    radius: float = 6.0
    block: float = 4.0
    chip: float = 3.0
    sheen: float = 0.0
    round_bars: bool = False
    calm: float = 1.0  # Reifen-/Bremsfarben: kleiner = weniger grell


def _rgba(s: str) -> QColor:
    """#rrggbb oder #rrggbbaa (Alpha hinten wie in CSS)."""
    s = s.lstrip("#")
    r, g, b = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    a = int(s[6:8], 16) if len(s) == 8 else 255
    return QColor(r, g, b, a)


STYLES: dict[str, Style] = {
    "design_1": Style(
        key="design_1",
        name="Langstrecke",
        hint="Schwarz, Klassenfarben laufen in die Zeilen",
        font="Roboto",
        colors={
            "WHITE": "#f4f5f7",
            "DIM": "#8f949e",
            "GAIN": "#45d873",
            "LOSS": "#ff5a52",
            "PB": "#45d873",
            "OB": "#b975ff",
            "ME": "#5a606c",
            "ME_BAR": "#f4f5f7",
            "ORANGE": "#ff9a3c",
            "RED": "#ff5248",
            "BLUE": "#62a8ff",
            "VE_BLUE": "#4b93ff",
            "HDR_BG": "#0a0b0ef2",
            "ROW_A": "#101116f0",
            "ROW_B": "#15171df0",
            "ME_BG": "#4d525df0",
            "GAP_BG": "#0a0b0ecc",
            "PANEL_BG": "#0c0d11f0",
            "FC_BG": "#0c0d11f0",
            "REL_ME_BG": "#4d525df0",
            "REL_ME_BAR": "#f4f5f7",
            "LAP_UP": "#ff7468",
            "LAP_DOWN": "#69adff",
            "NUM": "#a9aeb8",
            "STINT": "#f2c230",
            "THROTTLE": "#45d873",
            "BRAKE": "#ff5248",
            "TRACK": "#ffffff1f",
            "LINE": "#ffffff1c",
            "CHIP": "#ffffff1c",
            "SOFT": "#ffffffb8",
            "EDGE": "#ffffff14",
            "ACCENT": "#f2c230",
            "WINDOW": "#45d873",
        },
        classes={
            "hyper": "#f0c62c",
            "lmp2": "#3d8ef0",
            "lmp3": "#9a62ea",
            "gt3": "#e8357f",
            "gte": "#ff9a3c",
        },
        drivers=("#5fb4ff", "#f2c230", "#c08bff", "#5fdc93"),
        class_label="square",
        wash=0.62,
        rel_stripe=True,
        me_outline="#f4f5f7b0",
        me_fade=0.45,
        radius=6.0,
        block=4.0,
        chip=3.0,
        sheen=0.05,
        calm=0.8,
    ),
    "design_2": Style(
        key="design_2",
        name="Türkis",
        hint="Durchsichtig wie Glas, Grün-Türkis",
        font="Inter",
        colors={
            "WHITE": "#f4faf9",
            "DIM": "#9db0b0",
            "GAIN": "#34e39a",
            "LOSS": "#ff5f6d",
            "PB": "#34e39a",
            "OB": "#c983ff",
            "ME": "#17806a",
            "ME_BAR": "#34e39a",
            "ORANGE": "#ffb04a",
            "RED": "#ff5f6d",
            "BLUE": "#45d6ea",
            "VE_BLUE": "#45d6ea",
            "HDR_BG": "#050b0cb4",
            "ROW_A": "#070e10b0",
            "ROW_B": "#0f191bb0",
            "ME_BG": "#4a6a68e0",
            "GAP_BG": "#04080a80",
            "PANEL_BG": "#060d0fb8",
            "FC_BG": "#060d0fb8",
            "REL_ME_BG": "#4a6a68e0",
            "REL_ME_BAR": "#34e39a",
            "LAP_UP": "#ff8790",
            "LAP_DOWN": "#5fd9ec",
            "NUM": "#c9d6d6",
            "STINT": "#f4faf9",
            "THROTTLE": "#34e39a",
            "BRAKE": "#ff5f6d",
            "TRACK": "#ffffff24",
            "LINE": "#ffffff20",
            "CHIP": "#ffffff20",
            "SOFT": "#ffffffc4",
            "EDGE": "#7dffd62e",
            "ACCENT": "#ffc857",
            "WINDOW": "#34e39a",
        },
        classes={
            "hyper": "#45d6ea",
            "lmp2": "#c983ff",
            "lmp3": "#ffc857",
            "gt3": "#34e39a",
            "gte": "#ffa04a",
        },
        drivers=("#45d6ea", "#ffc857", "#c99bff", "#34e39a"),
        class_label="text",
        wash=0.3,
        pos="class",
        me_fade=0.35,
        radius=9.0,
        block=7.0,
        chip=5.0,
        sheen=0.05,
        round_bars=True,
        calm=0.82,
    ),
    "design_3": Style(
        key="design_3",
        name="Boxenfunk",
        hint="Nachtblau mit Blau und Bernstein",
        font="Exo2",
        colors={
            "WHITE": "#ffffff",
            "DIM": "#9aa6b8",
            "GAIN": "#4fdc7c",
            "LOSS": "#ff7a66",
            "PB": "#4fdc7c",
            "OB": "#b983ff",
            "ME": "#3a66b5",
            "ME_BAR": "#ffb21e",
            "ORANGE": "#ffa033",
            "RED": "#ff5650",
            "BLUE": "#6db0ff",
            "VE_BLUE": "#4b8dff",
            "HDR_BG": "#1a202bee",
            "ROW_A": "#171d28e6",
            "ROW_B": "#1d2431e6",
            "ME_BG": "#345ca6f0",
            "GAP_BG": "#10151ec8",
            "PANEL_BG": "#171d28ec",
            "FC_BG": "#171d28ec",
            "REL_ME_BG": "#345ca6f0",
            "REL_ME_BAR": "#ffb21e",
            "LAP_UP": "#ff8a76",
            "LAP_DOWN": "#8bbcff",
            "NUM": "#c3ccd9",
            "STINT": "#ffffff",
            "THROTTLE": "#4fdc7c",
            "BRAKE": "#ff5650",
            "TRACK": "#ffffff20",
            "LINE": "#ffffff1c",
            "CHIP": "#ffffff1c",
            "SOFT": "#ffffffc0",
            "EDGE": "#ffffff1a",
            "ACCENT": "#ffb21e",
            "WINDOW": "#4fdc7c",
        },
        classes={
            "hyper": "#f0524f",
            "lmp2": "#4a94f5",
            "lmp3": "#b07aee",
            "gt3": "#42cf78",
            "gte": "#ffa033",
        },
        drivers=("#5cb8ff", "#ffb21e", "#b795ff", "#6fdc96"),
        class_label="pill",
        wash=0.16,
        me_fade=0.55,
        radius=8.0,
        block=6.0,
        chip=4.0,
        sheen=0.07,
        round_bars=True,
        calm=0.8,
    ),
    # Nach Roberts Stream-Bild vom 29.11.2026: fast schwarze, leicht durchsichtige Zeilen,
    # helle Platz-Spalte links, eigene Zeile hellgrau, weiße fette Schrift, Nummern grau
    "design_4": Style(
        key="design_4",
        name="Stream",
        hint="Schwarz, helle Platz-Spalte, eckig",
        font="Inter",
        colors={
            "WHITE": "#f5f6f8",
            "DIM": "#8e939c",
            "GAIN": "#3fd46a",
            "LOSS": "#f55454",
            "PB": "#3fd46a",
            "OB": "#b25cff",
            "ME": "#5b606b",
            "ME_BAR": "#f5f6f8",
            "ORANGE": "#f0a53a",
            "RED": "#f04848",
            "BLUE": "#4f8df5",
            "VE_BLUE": "#4f8df5",
            "HDR_BG": "#0c0d10e0",
            "ROW_A": "#0c0d10cc",
            "ROW_B": "#121317cc",
            "ME_BG": "#4a4d55d8",
            "GAP_BG": "#0c0d10a0",
            "PANEL_BG": "#0c0d10dc",
            "FC_BG": "#0c0d10dc",
            "REL_ME_BG": "#4a4d55d8",
            "REL_ME_BAR": "#f5f6f8",
            "LAP_UP": "#f07a62",
            "LAP_DOWN": "#6fa8ff",
            "NUM": "#9aa0aa",
            "STINT": "#f5f6f8",
            "THROTTLE": "#2fe08a",
            "BRAKE": "#e8384a",
            "TRACK": "#ffffff1e",
            "LINE": "#ffffff1e",
            "CHIP": "#ffffff1c",
            "SOFT": "#ffffffbe",
            "EDGE": "#ffffff00",
            "ACCENT": "#f0c419",
            "WINDOW": "#3fd46a",
        },
        classes={
            "hyper": "#f0c419",
            "lmp2": "#4f8df5",
            "lmp3": "#a46cf0",
            "gt3": "#3fd46a",
            "gte": "#f0a53a",
        },
        drivers=("#4f8df5", "#f0c419", "#a46cf0", "#3fd46a"),
        class_label="text",
        pos="strip",
        radius=3.0,
        block=2.0,
        chip=2.0,
        calm=0.8,
    ),
}

ORDER = ("design_1", "design_2", "design_3", "design_4")

# Was gerade gilt (von den Widgets beim Zeichnen gelesen)
current: Style = STYLES[DEFAULT]
_class_colors: dict[str, QColor] = {}


def get(key: str | None) -> Style:
    return STYLES.get(key or DEFAULT, STYLES[DEFAULT])


def apply_style(key: str | None) -> Style:
    """Style für alle Overlays setzen. Unbekannter Name = Boxenfunk."""
    global current
    st = get(key)
    current = st
    for role, value in st.colors.items():
        col = getattr(base, role, None)
        if isinstance(col, QColor):
            col.setRgba(_rgba(value).rgba())
    _class_colors.clear()
    _class_colors.update({k: _rgba(v) for k, v in st.classes.items()})
    for col, value in zip(base.DRIVERS, st.drivers, strict=True):
        col.setRgba(_rgba(value).rgba())
    f = base.Form
    f.radius, f.block, f.chip = st.radius, st.block, st.chip
    f.sheen, f.round_bars = st.sheen, st.round_bars
    base.set_font_style(st.font)
    return st


def soften(c: QColor) -> QColor:
    """Grelle Messfarben (Reifen, Bremsen) an den Style anpassen. Der Farbton bleibt, damit
    kalt/gut/heiß weiter so aussieht wie in TinyPedal."""
    h, s, v, a = c.getHsv()
    return QColor.fromHsv(
        max(0, h), int(s * current.calm), int(v * (0.55 + 0.45 * current.calm)), a
    )


def class_color(cls: str) -> QColor:
    key = cls.lower().replace(" ", "").replace("lmgt3", "gt3")
    if not _class_colors:
        apply_style(current.key)
    for k, col in _class_colors.items():
        if k in key:
            return col
    return QColor(160, 170, 185)


def me_outline() -> QColor | None:
    return _rgba(current.me_outline) if current.me_outline else None
