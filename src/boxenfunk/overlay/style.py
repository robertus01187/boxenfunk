"""Styles: ein Satz Farben und eine Schrift für alle Overlays, umschaltbar.

Vorlage sind die Style-Entwürfe aus dem Design-Thread (Projektordner design/styles.html):
design_1 = schwarz mit kräftigen Klassenfarben (RACE.-Bilder), design_2 = durchsichtig mit
Grün-Türkis, design_3 = unser bisheriges Aussehen. Die Namen sind Platzhalter.

Wie TinyPedal: Dort hat jedes Widget eigene Farbeinstellungen (``font_color_*``,
``bkg_color_*`` in den Widget-Einstellungen), Klassenfarben stehen gesammelt in
``classes.json``, und „Global Font Override“ setzt eine Schrift für alle Widgets auf einmal.
Einen fertigen Style-Umschalter hat TinyPedal nicht. Boxenfunk bündelt deshalb genau diese
Werte (Farben je Rolle, Klassenfarben, Schrift) zu einem Style, der für alle Widgets gilt.
Feinere Farben je Widget kommen später mit den Einstellungsfenstern.

Umsetzung: Die Farben in ``overlay.base`` sind QColor-Objekte, die alle Widgets teilen.
``apply_style`` färbt sie an Ort und Stelle um, so zeichnet jedes Widget beim nächsten Bild
im neuen Style, ohne dass sich der Zeichen-Code ändern muss.
"""

from __future__ import annotations

from dataclasses import dataclass, field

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
    # Positionszahl: plain | filled (Feld in Klassenfarbe) | class (Zahl) | strip (helle Spalte)
    pos: str = "plain"
    class_label: str = "pill"  # Klassen-Kopf: pill+Linie | square (Quadrat+Text) | text
    rel_stripe: bool = False  # Relative: Klassenfarbe als Verlauf am linken Rand
    me_outline: str | None = None  # eigene Zeile mit dünnem Rahmen in dieser Farbe
    extra: dict[str, str] = field(default_factory=dict)


def _rgba(s: str) -> QColor:
    """#rrggbb oder #rrggbbaa (Alpha hinten wie in CSS)."""
    s = s.lstrip("#")
    r, g, b = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    a = int(s[6:8], 16) if len(s) == 8 else 255
    return QColor(r, g, b, a)


# Bisheriges Aussehen, Wert für Wert aus overlay/base.py und widgets.py übernommen
_AKTUELL = {
    "WHITE": "#ffffff",
    "DIM": "#9aa3b0",
    "GAIN": "#52e05a",
    "LOSS": "#ff7a62",
    "PB": "#1fbf4a",
    "OB": "#b23cff",
    "ME": "#1e8b96",
    "ME_BAR": "#38c6d4",
    "ORANGE": "#ff9f1c",
    "RED": "#ff4040",
    "BLUE": "#5aa9ff",
    "VE_BLUE": "#3d8bfd",
    "HDR_BG": "#1a1e26e1",
    "ROW_A": "#161e2ad7",
    "ROW_B": "#1e2634d7",
    "ME_BG": "#1a6e78eb",
    "GAP_BG": "#0f141cc8",
    "PANEL_BG": "#141b26e1",
    "FC_BG": "#0e1014e8",
    "REL_ME_BG": "#c8a24aeb",
    "REL_ME_BAR": "#f5c518",
    "LAP_UP": "#ff7a62",
    "LAP_DOWN": "#7db7ff",
    "NUM": "#ffffff",
    "STINT": "#ffffff",
    "THROTTLE": "#3ddc54",
    "BRAKE": "#ff4040",
}

STYLES: dict[str, Style] = {
    "design_1": Style(
        key="design_1",
        name="design_1",
        hint="Schwarz, kräftige Klassenfarben",
        font="Roboto",
        colors={
            **_AKTUELL,
            "WHITE": "#f2f3f5",
            "DIM": "#8b8f98",
            "GAIN": "#3ed36b",
            "LOSS": "#ff4b4b",
            "PB": "#3ed36b",
            "OB": "#b25cff",
            "ME_BAR": "#e6e8ec",
            "ORANGE": "#ff8a1e",
            "RED": "#ff4b4b",
            "BLUE": "#5aa9ff",
            "HDR_BG": "#0b0c0ff0",
            "ROW_A": "#121318f0",
            "ROW_B": "#0f1014f0",
            "ME_BG": "#2a2d35f5",
            "GAP_BG": "#0b0c0fe6",
            "PANEL_BG": "#0b0c0ff0",
            "FC_BG": "#0b0c0ff0",
            "REL_ME_BG": "#2a2d35f5",
            "REL_ME_BAR": "#e6e8ec",
            "LAP_UP": "#ff5d5d",
            "LAP_DOWN": "#5aa9ff",
            "NUM": "#d9dbe0",
            "STINT": "#f5c518",
            "THROTTLE": "#3ed36b",
            "BRAKE": "#ff4b4b",
        },
        classes={
            "hyper": "#e8c21e",
            "lmp2": "#2f7fd8",
            "lmp3": "#8a4fd8",
            "gt3": "#d81b7a",
            "gte": "#ff8a1e",
        },
        pos="filled",
        class_label="square",
        rel_stripe=True,
        me_outline="#e6e8ec",
    ),
    "design_2": Style(
        key="design_2",
        name="design_2",
        hint="Durchsichtig, Grün-Türkis",
        font="Inter",
        colors={
            **_AKTUELL,
            "WHITE": "#f4f7f8",
            "DIM": "#93a2a8",
            "GAIN": "#2fe08a",
            "LOSS": "#ff4d5e",
            "PB": "#2fe08a",
            "OB": "#c56cff",
            "ME_BAR": "#2fe08a",
            "ORANGE": "#ff9f1c",
            "RED": "#ff4d5e",
            "BLUE": "#3ad1e8",
            "VE_BLUE": "#3ad1e8",
            "HDR_BG": "#04080ab8",
            "ROW_A": "#080e10b8",
            "ROW_B": "#131a1cbc",
            "ME_BG": "#283234c8",
            "GAP_BG": "#04080a8c",
            "PANEL_BG": "#080e10b8",
            "FC_BG": "#080e10c4",
            "REL_ME_BG": "#283234c8",
            "REL_ME_BAR": "#2fe08a",
            "LAP_UP": "#ff4d5e",
            "LAP_DOWN": "#3ad1e8",
            "NUM": "#f4f7f8",
            "STINT": "#f4f7f8",
            "THROTTLE": "#2fe08a",
            "BRAKE": "#ff4d5e",
        },
        classes={
            "hyper": "#3ad1e8",
            "lmp2": "#c56cff",
            "lmp3": "#f0c14a",
            "gt3": "#2fe08a",
            "gte": "#ff9f1c",
        },
        pos="class",
        class_label="text",
    ),
    "design_3": Style(
        key="design_3",
        name="design_3",
        hint="Bisheriges Aussehen",
        font="Exo2",
        colors=dict(_AKTUELL),
        classes={
            "hyper": "#e64646",
            "lmp2": "#468ceb",
            "lmp3": "#aa6ee6",
            "gt3": "#3cc86e",
            "gte": "#f09628",
        },
    ),
    # Nach Roberts Stream-Bild vom 29.11.2026: fast schwarze, leicht durchsichtige Zeilen,
    # helle Platz-Spalte links, eigene Zeile hellgrau, weiße fette Schrift, Nummern grau
    "design_4": Style(
        key="design_4",
        name="design_4",
        hint="Stream-Look: schwarz, helle Platz-Spalte",
        font="Inter",
        colors={
            **_AKTUELL,
            "WHITE": "#f5f6f8",
            "DIM": "#8e939c",
            "GAIN": "#3fd46a",
            "LOSS": "#f04848",
            "PB": "#3fd46a",
            "OB": "#b25cff",
            "ME_BAR": "#f5f6f8",
            "ORANGE": "#f0a53a",
            "RED": "#f04848",
            "BLUE": "#4f8df5",
            "VE_BLUE": "#4f8df5",
            "HDR_BG": "#0c0d10e0",
            "ROW_A": "#0c0d10c8",
            "ROW_B": "#111216c8",
            "ME_BG": "#4a4d55d8",
            "GAP_BG": "#0c0d10a0",
            "PANEL_BG": "#0c0d10d8",
            "FC_BG": "#0c0d10e0",
            "REL_ME_BG": "#4a4d55d8",
            "REL_ME_BAR": "#f5f6f8",
            "LAP_UP": "#f07a62",
            "LAP_DOWN": "#6fa8ff",
            "NUM": "#9aa0aa",
            "STINT": "#f5f6f8",
            "THROTTLE": "#2fe08a",
            "BRAKE": "#e0303f",
        },
        classes={
            "hyper": "#f0c419",
            "lmp2": "#4f8df5",
            "lmp3": "#a46cf0",
            "gt3": "#3fd46a",
            "gte": "#f0a53a",
        },
        pos="strip",
        class_label="text",
    ),
}

ORDER = ("design_1", "design_2", "design_3", "design_4")

# Was gerade gilt (von den Widgets beim Zeichnen gelesen)
current: Style = STYLES[DEFAULT]
_class_colors: dict[str, QColor] = {}


def get(key: str | None) -> Style:
    return STYLES.get(key or DEFAULT, STYLES[DEFAULT])


def apply_style(key: str | None) -> Style:
    """Style für alle Overlays setzen. Unbekannter Name = bisheriges Aussehen."""
    global current
    st = get(key)
    current = st
    for role, value in st.colors.items():
        col = getattr(base, role, None)
        if isinstance(col, QColor):
            col.setRgba(_rgba(value).rgba())
    _class_colors.clear()
    _class_colors.update({k: _rgba(v) for k, v in st.classes.items()})
    base.set_font_style(st.font)
    return st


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
