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
            ),
            hint="Schrift nur für dieses Widget. „Wie im Style“ nimmt die Schrift des Styles.",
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
