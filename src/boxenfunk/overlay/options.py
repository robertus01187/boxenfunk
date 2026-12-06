"""Einstellungen je Widget: was es gibt, welche Werte erlaubt sind, wie sie heißen.

Jedes Overlay listet seine Einstellungen in ``OPTIONS`` (Liste von ``Opt``). Daraus baut das
Startfenster unter „Bearbeiten“ automatisch die Reiter mit Schaltern, Auswahlfeldern, Zahlen,
Schiebereglern, Farben und Bausteinlisten (overlay/einstellungen.py). Gespeichert werden nur
Werte, die vom Standard abweichen, unter ``widget_einstellungen`` → Widget → Name.

Vorbild TinyPedal (GPLv3, github.com/TinyPedal/TinyPedal, ``setting/default_widget.py``): dort
hat jedes Widget eine flache Liste aus ``show_*``-Schaltern, ``font_color_*``/``bkg_color_*``-
Farben, Zahlen und ``display_order_*`` für die Reihenfolge. Boxenfunk bündelt das nach den
Entwürfen aus dem Design-Thread in Reiter und zieht die Reihenfolge als Bausteinliste zusammen.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from PySide6.QtGui import QColor


@dataclass(frozen=True)
class Opt:
    """Eine Einstellung.

    kind:
      bool    – Haken
      choice  – Auswahl aus ``choices`` ((Wert, Text), …)
      int     – ganze Zahl von ``lo`` bis ``hi``
      float   – Zahl mit ``step``
      slider  – Schieberegler von ``lo`` bis ``hi`` (ganze Zahl, meist Prozent)
      color   – Farbe "#rrggbb"; Standard ``None`` = Farbe des Styles
      order   – Bausteine: Liste der gezeigten Schlüssel in ihrer Reihenfolge;
                ``choices`` = alle Bausteine ((Schlüssel, Name, Erklärung), …)
    """

    key: str
    label: str
    kind: str
    default: Any
    tab: str = "Allgemein"
    choices: tuple = ()
    lo: float = 0
    hi: float = 100
    step: float = 1
    suffix: str = ""
    hint: str = ""  # Erklärung (Tooltip)
    group: str = ""  # Zwischenüberschrift im Reiter
    note: str = ""  # Hinweistext unter dem Feld (z. B. bei Bausteinen)


def common_look(tab: str = "Hintergrund", bright: bool = True) -> tuple[Opt, ...]:
    """Schrift, Deckkraft und Helligkeit: haben alle Widgets."""
    out = [
        Opt(
            "schrift",
            "Schrift",
            "choice",
            "style",
            tab,
            (
                ("style", "Wie im Style"),
                ("Exo2", "Exo 2"),
                ("Roboto", "Roboto"),
                ("Inter", "Inter"),
                ("Rajdhani", "Rajdhani"),
                ("Titillium", "Titillium"),
                ("Barlow", "Barlow Cond."),
            ),
            hint="Schrift nur für dieses Widget. „Wie im Style“ nimmt die Schrift des Styles.",
        ),
        Opt(
            "schmal",
            "Schmal",
            "bool",
            False,
            tab,
            hint="Buchstaben etwas enger zusammen, damit lange Namen besser passen.",
        ),
        Opt(
            "deckkraft",
            "Deckkraft Hintergrund",
            "slider",
            100,
            tab,
            lo=20,
            hi=100,
            suffix=" %",
            hint="100 % = wie im Style. Weniger = das Spiel scheint stärker durch.",
        ),
    ]
    if bright:
        out.append(
            Opt(
                "helligkeit",
                "Helligkeit Hintergrund",
                "slider",
                100,
                tab,
                lo=50,
                hi=250,
                suffix=" %",
                hint="100 % = wie im Style, mehr = heller.",
            )
        )
    return tuple(out)


def defaults(options: tuple[Opt, ...]) -> dict[str, Any]:
    return {o.key: (list(o.default) if o.kind == "order" else o.default) for o in options}


def clean(opt: Opt, value: Any) -> Any:
    """Gespeicherten Wert prüfen; Unsinn (alte oder kaputte Datei) wird zum Standard."""
    try:
        if opt.kind == "bool":
            return bool(value)
        if opt.kind == "choice":
            vals = [c[0] for c in opt.choices]
            return value if value in vals else opt.default
        if opt.kind in ("int", "slider"):
            return int(min(opt.hi, max(opt.lo, int(value))))
        if opt.kind == "float":
            return float(min(opt.hi, max(opt.lo, float(value))))
        if opt.kind == "color":
            if value is None:
                return None
            return value if QColor(str(value)).isValid() else opt.default
        if opt.kind == "order":
            keys = [c[0] for c in opt.choices]
            out = [k for k in value if k in keys]
            return list(dict.fromkeys(out))
    except (TypeError, ValueError):
        pass
    return list(opt.default) if opt.kind == "order" else opt.default


def load(options: tuple[Opt, ...], saved: dict[str, Any] | None) -> dict[str, Any]:
    vals = defaults(options)
    by_key = {o.key: o for o in options}
    for k, v in (saved or {}).items():
        if k in by_key:
            vals[k] = clean(by_key[k], v)
    return vals


def changed_only(options: tuple[Opt, ...], vals: dict[str, Any]) -> dict[str, Any]:
    """Nur die Werte, die vom Standard abweichen (so bleibt die Datei klein und neue
    Standardwerte späterer Versionen wirken bei allem, was du nicht angefasst hast)."""
    d = defaults(options)
    return {k: v for k, v in vals.items() if k in d and v != d[k]}


# Was es nur in einem Spiel gibt (wie ``ONLY`` in den Entwürfen design/*-einstellungen.html):
# (Widget, Einstellung) → {Baustein/Auswahlwert oder None für die ganze Einstellung: Spiel}.
# Im Einstellfenster wird es im anderen Spiel durchgestrichen.
GAME_ONLY: dict[tuple[str, str], dict[str | None, str]] = {
    ("standings", "spalten"): {"ve": "lmu", "lic": "iracing"},
    ("standings", "kopf_bausteine"): {"sof": "iracing", "hum": "iracing", "wind": "iracing"},
    ("standings", "kopf2_bausteine"): {"sof": "iracing", "hum": "iracing", "wind": "iracing"},
    ("relative", "lizenz"): {None: "iracing"},
    ("standings", "pit_req"): {None: "lmu"},
    ("standings", "pit_req_farbe"): {None: "lmu"},
    ("standings", "ve_ok"): {None: "lmu"},
    ("standings", "ve_grenze1"): {None: "lmu"},
    ("standings", "ve_mittel"): {None: "lmu"},
    ("standings", "ve_grenze2"): {None: "lmu"},
    ("standings", "ve_knapp"): {None: "lmu"},
    ("relative", "kopf_bausteine"): {
        "vecap": "lmu",
        "tyrewear": "lmu",
        "sof": "iracing",
        "hum": "iracing",
        "wind": "iracing",
    },
    ("relative", "fuss_bausteine"): {
        "vecap": "lmu",
        "tyrewear": "lmu",
        "sof": "iracing",
        "hum": "iracing",
        "wind": "iracing",
    },
    ("relative", "pit_req"): {None: "lmu"},
    ("relative", "pit_req_farbe"): {None: "lmu"},
    ("energie", "basis"): {None: "lmu"},
    ("energie", "bausteine"): {"ve": "lmu"},
    ("inputs", "tc_markieren"): {None: "lmu"},
    ("inputs", "tc_farbe"): {None: "lmu"},
    ("inputs", "led_tc"): {None: "lmu"},
    ("inputs", "led_tc_an"): {None: "lmu"},
    ("inputs", "lock_vorne"): {None: "lmu"},
    ("inputs", "lock_hinten"): {None: "lmu"},
    ("inputs", "lock_farbe"): {None: "lmu"},
    ("inputs", "spin"): {None: "lmu"},
    ("inputs", "spin_farbe"): {None: "lmu"},
    ("inputs", "schlupf"): {None: "lmu"},
    ("inputs", "sb_auto"): {None: "iracing"},
    ("flaggen", "flaggen"): {"pit": "lmu"},
}
GAME_NAMES = {"lmu": "LMU", "iracing": "iRacing"}

# Einstellungen, die das Spiel selbst liefert, wenn ein Schalter an ist (grünes „auto“ im Entwurf):
# (Widget, Einstellung) → (Schalter, Spiele, in denen es automatisch kommt, Hinweis sonst)
AUTO_BY: dict[tuple[str, str], tuple[str, tuple[str, ...], str]] = {
    ("cod", "reifen"): ("boxenmenue", ("lmu", "iracing"), ""),
    ("cod", "fahrer"): (
        "boxenmenue",
        ("lmu",),
        "iRacing verrät den Fahrerwechsel nicht, bitte selbst einstellen",
    ),
}


def only_in(widget: str, opt_key: str, choice: str | None = None) -> str | None:
    """Spiel, in dem es diese Einstellung bzw. diesen Baustein nur gibt (sonst ``None``)."""
    return GAME_ONLY.get((widget, opt_key), {}).get(choice)


def available(widget: str, opt_key: str, game: str, choice: str | None = None) -> bool:
    g = only_in(widget, opt_key, choice)
    return g is None or g == game
