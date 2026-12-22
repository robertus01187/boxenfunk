"""Steuerung des Prototyps: Datenquelle abfragen, Overlays füttern, Startfenster, Einstellungen.

Startfenster (vereinfacht nach dem Muster „Grundriss A“): Status, Widgets an/aus, Größe,
„Overlays verschieben“. Positionen und Auswahl werden gespeichert und beim nächsten Start geladen.
"""

from __future__ import annotations

import contextlib
import copy
import json
import logging
import os
import shutil
import sys
import threading
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QPoint, QRect, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QApplication,
    QMessageBox,
    QWidget,
)

from boxenfunk import __version__, updater
from boxenfunk.core.pitloss import PitLoss
from boxenfunk.core.teamcar import TeamCar, car_label
from boxenfunk.core.tracker import SessionTracker
from boxenfunk.engineer.sammler import Collector
from boxenfunk.overlay import options, startfenster, system
from boxenfunk.overlay.anim import DEFAULT as ANIM_DEFAULT
from boxenfunk.overlay.base import Overlay
from boxenfunk.overlay.style import apply_style
from boxenfunk.overlay.widgets import (
    DeltaOverlay,
    DoomOverlay,
    EnergyOverlay,
    FlagsOverlay,
    FuelCalcOverlay,
    InputsOverlay,
    Logos,
    RelativeOverlay,
    StandingsOverlay,
    StrategyOverlay,
    TyresOverlay,
    WeatherOverlay,
)
from boxenfunk.strategy.stints import StintLog

log = logging.getLogger(__name__)

# Voreinstellungen je Spielsituation: welche Widgets an sind, Position, Größe und Form
# und je Spiel (LMU, iRacing) eigene Einstellungen der Widgets („Bearbeiten“), wie im Entwurf.
PRESETS = (
    ("training", "Training"),
    ("quali", "Quali"),
    ("rennen", "Rennen"),
    ("wiederholung", "Wiederholung"),
    ("garage", "Garage"),
    ("zuschauen", "Zuschauen (Teamauto)"),
)
GAMES = (("lmu", "LMU"), ("iracing", "iRacing"))
PRESET_KEYS = ("an", "positionen", "skalen", "strecken")
# Widgets mit Reiter „Animation“ (Positionswechsel)
ANIM_WIDGETS = {"standings": "Standings", "relative": "Relative"}


def game_of(st) -> str:
    """Welches Spiel die Daten liefert ("lmu" oder "iracing")."""
    sim = str(getattr(st, "sim", "") or "").lower()
    return "iracing" if sim.startswith("ir") else "lmu"


def situation_of(st) -> str:
    """Welche Voreinstellung gerade passt."""
    from boxenfunk.model.race_state import SessionKind

    if getattr(st, "replay", False):
        return "wiederholung"
    if st.spectating:
        return "zuschauen"
    if getattr(st, "garage", False):
        return "garage"
    return {SessionKind.QUALI: "quali", SessionKind.RENNEN: "rennen"}.get(
        st.session_kind, "training"
    )


# „Stream-Look übernehmen“ (Roberts Bild vom 29.11.2026): Style, Widget-Einstellungen und
# Anordnung mit einem Klick. Nur diese Einstellungen werden gesetzt, alle anderen bleiben.
STREAM_STYLE = "design_4"
STREAM_OPTS = {
    "standings": {
        "kopf": True,
        "kopf_bausteine": ["klasse", "sess", "time", "lapof", "sof"],
        "kopf2_bausteine": ["air", "track", "hum", "grip"],
        "kopf_ausrichtung": "verteilt",
        "spalten": ["pos", "gain", "num", "logo", "name", "lic", "gap", "last", "tyre"],
    },
    "relative": {
        "kopf": True,
        "kopf_bausteine": ["air", "track", "sof", "inc", "clock"],
        "kopf_verteilt": True,
        "lizenz": True,
        "fuss": False,
    },
    "inputs": {"schaltblitze": True, "sb_seiten": "beide", "sb_anzahl": "8"},
}
STREAM_ON = ("standings", "relative", "inputs", "wetter")
# Ohne Garage: dort ist im Entwurf alles aus
STREAM_SITS = ("training", "quali", "rennen", "wiederholung", "zuschauen")

SCALES = {"S": 0.8, "M": 1.0, "L": 1.25, "XL": 1.5}

# Startpositionen als Anteil der Bildschirmgröße (links/oben)
DEFAULT_POS = {
    "standings": (0.02, 0.05),
    "relative": (0.70, 0.55),
    "delta": (0.44, 0.04),
    "inputs": (0.40, 0.84),
    "energie": (0.72, 0.30),
    "spritrechner": (0.72, 0.06),
    "flaggen": (0.44, 0.16),
    "reifen": (0.84, 0.72),
    "wetter": (0.72, 0.44),
    "cod": (0.02, 0.50),
    "strategie": (0.36, 0.58),
}


def app_dir() -> Path:
    """Ordner der exe (bzw. aktueller Ordner beim Entwickeln)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd()


def on_screen(rect: QRect, screens: list[QRect], margin: int = 40) -> QPoint:
    """Platz für ein Widget, das man auch sieht.

    Liegt es mit mindestens ``margin`` Pixeln auf einem Bildschirm, bleibt es dort. Sonst (Monitor
    abgesteckt, Auflösung kleiner) rückt es an die nächste Stelle des ersten Bildschirms."""
    for s in screens:
        seen = s.intersected(rect)
        if seen.width() >= min(margin, rect.width()) and seen.height() >= min(
            margin, rect.height()
        ):
            return rect.topLeft()
    if not screens:
        return rect.topLeft()
    s = screens[0]
    x = min(max(rect.x(), s.x()), max(s.x(), s.x() + s.width() - rect.width()))
    y = min(max(rect.y(), s.y()), max(s.y(), s.y() + s.height() - rect.height()))
    return QPoint(x, y)


def config_path() -> Path:
    base = os.environ.get("APPDATA")
    root = Path(base) / "Boxenfunk" if base else Path.home() / ".config" / "boxenfunk"
    return root / "prototyp.json"


def _backup_path(path: Path) -> Path:
    return path.with_name(f"{path.stem}.sicher{path.suffix}")


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def load_config(path: Path) -> dict[str, Any]:
    """Einstellungen laden. Ist die Datei beschädigt, gilt die Sicherung vom letzten Start."""
    data = _read_json(path)
    backup = _backup_path(path)
    if data is not None:
        with contextlib.suppress(OSError):
            shutil.copyfile(path, backup)
        return data
    if not path.exists():
        return {}
    log.error("%s ist beschädigt, nehme die Sicherung", path.name)
    with contextlib.suppress(OSError):
        shutil.copyfile(path, path.with_name(f"{path.stem}.kaputt{path.suffix}"))
    return _read_json(backup) or {}


def save_config(path: Path, cfg: dict[str, Any]) -> None:
    """Erst in eine zweite Datei schreiben, dann austauschen: Stürzt der PC mittendrin ab,
    bleiben die alten Einstellungen ganz."""
    tmp = path.with_name(path.name + ".neu")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    except OSError as e:
        log.warning("Einstellungen nicht gespeichert (%s): %s", path.name, e)


class Controller(QObject):
    def __init__(
        self,
        source,
        cfg_path: Path | None = None,
        logo_dir: Path | None = None,
        check_updates: bool = False,
        recorder_factory=None,
        rec_dir: Path | None = None,
    ) -> None:
        super().__init__()
        self.source = source
        self.recording = Aufnahme(recorder_factory, rec_dir)
        self.tracker = SessionTracker()
        self.cfg_path = cfg_path or config_path()
        self.cfg = load_config(self.cfg_path)
        self.teamcar = TeamCar(self.cfg.get("teamauto"))
        self.engineer = Collector()  # sammelt das Rennen für die Renningenieur-Seite
        self.engineer_dialog = None
        # Style (Farben und Schrift aller Overlays) vor dem Bau der Widgets setzen
        apply_style(self.cfg.get("style"))
        self.logo_dir = logo_dir or (app_dir() / "Boxenfunk-Logos")
        logos = Logos(self.logo_dir)
        # Größe je Widget (im Verschiebe-Modus an der Ecke ziehen). Alte Einstellung S/M/L/XL
        # gilt als Startwert für alle.
        base = SCALES.get(self.cfg.get("groesse", "M"), 1.0)
        sizes = self.cfg.get("skalen", {})
        self.overlays: list[Overlay] = [
            StandingsOverlay(sizes.get("standings", base), logos),
            RelativeOverlay(sizes.get("relative", base), logos),
            DeltaOverlay(sizes.get("delta", base)),
            InputsOverlay(sizes.get("inputs", base)),
            EnergyOverlay(sizes.get("energie", base)),
            FuelCalcOverlay(sizes.get("spritrechner", base)),
            FlagsOverlay(sizes.get("flaggen", base)),
            TyresOverlay(sizes.get("reifen", base)),
            WeatherOverlay(sizes.get("wetter", base)),
            DoomOverlay(sizes.get("cod", base)),
            StrategyOverlay(sizes.get("strategie", base)),
        ]
        # Circle of Doom: Boxenverlust lernt immer mit (auch wenn das Widget aus ist), gelernte
        # Werte je Strecke in boxenverlust.json neben den Einstellungen
        self.pitloss_path = self.cfg_path.with_name("boxenverlust.json")
        self.pitloss = PitLoss(load_config(self.pitloss_path))
        cod = self._overlay("cod")
        cod.pitloss = self.pitloss
        cod.own_learner = False
        # Strategie: die Stint-Liste läuft ebenfalls immer mit und übersteht einen Neustart
        self.stints_path = self.cfg_path.with_name("stints.json")
        self.stints = StintLog.from_cfg(load_config(self.stints_path))
        strat = self._overlay("strategie")
        strat.pitloss, strat.log, strat.own_learner = self.pitloss, self.stints, False
        # Gestreckte Breite/Höhe je Widget (im Verschiebe-Modus an den Kanten ziehen)
        for o in self.overlays:
            sw, sh = self.cfg.get("strecken", {}).get(o.key, (1.0, 1.0))
            o.set_stretch(float(sw), float(sh))
        stand = self.overlays[0]
        # Spaltenbreiten (Bleistift im Verschiebe-Modus) und lange Namen
        stand.col_widths = {
            k: float(v)
            for k, v in self.cfg.get("standings_spalten", {}).items()
            if k in stand.DEFAULT_W
        }
        stand.relayout()
        for key in ANIM_WIDGETS:
            a = self._anim_cfg(key)
            self._overlay(key).anim.configure(a["art"], a["tempo"])
        self.enabled = {
            o.key: self.cfg.get("an", {}).get(o.key, o.default_on) for o in self.overlays
        }
        self._parked: dict[str, tuple[list[int], QPoint]] = {}  # siehe _move_visible
        self._last_errors: dict[str, str] = {}
        self._demo = None  # Beispielrennen für die Vorschau, erst beim ersten Öffnen
        self.has_data = False
        self._place_overlays()
        # Voreinstellungen je Spiel und Situation (beim ersten Start aus dem Altbestand)
        self._migrate_cfg()
        self.preset_mode = "auto"  # oder ein fester Schlüssel zum Bearbeiten
        self.game = self.cfg.get("spiel_zuletzt", "lmu")
        if self.game not in dict(GAMES):
            self.game = "lmu"
        self.preset = self.cfg.get("preset_zuletzt", "rennen")
        if self.preset not in dict(PRESETS):
            self.preset = "rennen"
        self._apply_preset(self.preset, self.game)
        for o in self.overlays:
            o.moved.connect(self._save)
        self._found_release = None
        self.overlays_hidden = False  # Taste F10
        self.state = None
        self.window = self._build_window()
        # Tasten im Spiel (nur Windows): F10 Overlays ein/aus, Strg+F10 verschieben
        self.hotkeys = system.Hotkeys()
        self.hotkeys.pressed.connect(self._on_hotkey)
        self.hotkeys.start()
        if system.IS_WIN:
            self.hotkey_label.setText(
                "Aktiv."
                if not self.hotkeys.failed
                else "Schon von einem anderen Programm belegt: "
                + ", ".join(system.HOTKEYS[k][0] for k in self.hotkeys.failed)
            )
        else:
            self.hotkey_label.setText("Tasten gibt es nur unter Windows.")
        if check_updates and self.cfg.get("update_auto", True):
            self._check_update_background()
        # Ganzes Feld 10-mal pro Sekunde, eigene Eingaben (Input-Graph, Delta) 60-mal
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(100)
        self.fast_timer = QTimer(self)
        self.fast_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.fast_timer.timeout.connect(self.tick_fast)
        self.fast_timer.start(16)
        # Fenster weg (z. B. Programmende): keine Daten mehr abfragen
        self.window.destroyed.connect(self.timer.stop)
        self.window.destroyed.connect(self.fast_timer.stop)

    # -- Fenster --

    def _place_overlays(self) -> None:
        screen = QGuiApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else None
        saved = self.cfg.get("positionen", {})
        for o in self.overlays:
            o.relayout()
            x, y = saved[o.key] if o.key in saved else self._default_pos(o.key, geo)
            self._move_visible(o, int(x), int(y))

    @staticmethod
    def _default_pos(key: str, geo: QRect | None) -> tuple[int, int]:
        if geo is None:
            return 100, 100
        fx, fy = DEFAULT_POS.get(key, (0.1, 0.1))
        return geo.x() + int(geo.width() * fx), geo.y() + int(geo.height() * fy)

    def _move_visible(self, o: Overlay, x: int, y: int) -> None:
        """Widget verschieben, aber nie dorthin, wo gerade kein Bildschirm ist.

        Der gewünschte Platz bleibt gemerkt: Ist der zweite Monitor nur heute aus, steht das
        Widget beim nächsten Mal wieder dort (außer du verschiebst es inzwischen)."""
        prim = QGuiApplication.primaryScreen()
        screens = sorted(QGuiApplication.screens(), key=lambda s: s is not prim)
        pt = on_screen(QRect(x, y, o.width(), o.height()), [s.availableGeometry() for s in screens])
        o.move(pt)
        if (pt.x(), pt.y()) == (x, y):
            self._parked.pop(o.key, None)
        else:
            self._parked[o.key] = ([x, y], pt)

    def _pos_of(self, o: Overlay) -> list[int]:
        wanted, shown = self._parked.get(o.key, (None, None))
        return list(wanted) if wanted is not None and shown == o.pos() else [o.x(), o.y()]

    def reset_positions(self) -> None:
        """Alle Widgets der aktiven Voreinstellung zurück an ihren Startplatz, normale Größe."""
        screen = QGuiApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else None
        for o in self.overlays:
            o.set_scale(1.0)
            o.set_stretch(1.0, 1.0)
            self._move_visible(o, *self._default_pos(o.key, geo))
        self._save()

    def _build_window(self) -> QWidget:
        """Startfenster (overlay/startfenster.py) bauen und mit dem Stand füllen."""
        w = startfenster.build(self)
        self.preset_box.blockSignals(True)
        self.preset_box.setCurrentIndex(max(0, self.preset_box.findData(self.preset_mode)))
        self.preset_box.blockSignals(False)
        self._refresh_start()
        return w

    # -- Startfenster: Anzeige aktuell halten --

    def _refresh_start(self) -> None:
        if not hasattr(self, "sit_buttons"):
            return
        presets = self._presets()
        for (key, sit), b in self.sit_buttons.items():
            on = self.enabled[key] if sit == self.preset else presets.get(sit, {}).get("an", {})
            b.blockSignals(True)
            b.setChecked(
                bool(on if isinstance(on, bool) else on.get(key, self._overlay(key).default_on))
            )
            b.blockSignals(False)
        for g, b in getattr(self, "game_buttons", {}).items():
            b.setChecked(g == self.game)
        for key, th in self.thumbs.items():
            th.dim = not self.enabled[key]
            th.update()
        label = dict(PRESETS)[self.preset]
        mode = "automatisch" if self.preset_mode == "auto" else "festgehalten zum Bearbeiten"
        self.preset_label.setText(f"Voreinstellung: {label} ({mode})")
        n_on = sum(1 for v in self.enabled.values() if v)
        self.widgets_ctx.setText(
            f"{dict(GAMES)[self.game]} · Voreinstellung „{label}“ ({mode}) · {n_on} von {len(self.overlays)} an"
        )
        for key, (pill, count, btn) in self.preset_rows.items():
            an = self.enabled if key == self.preset else presets.get(key, {}).get("an", {})
            k = sum(1 for o in self.overlays if an.get(o.key, o.default_on))
            count.setText(f"{k} von {len(self.overlays)} Widgets an")
            pill.setVisible(key == self.preset)
            pill.setObjectName("pill" if self.preset_mode == "auto" else "pilledit")
            pill.setText("aktiv" if self.preset_mode == "auto" else "wird bearbeitet")
            pill.style().unpolish(pill)
            pill.style().polish(pill)
            btn.setEnabled(self.preset_mode != key)

    def _choose_game(self, game: str) -> None:
        """Spiel in der Seitenleiste: dessen Voreinstellungen zeigen und bearbeiten."""
        self._switch_preset(self.preset, game)
        self._refresh_start()

    def _set_sit(self, key: str, sit: str, on: bool) -> None:
        """Buchstabe auf einer Widget-Kachel: Widget in dieser Situation zeigen oder nicht."""
        if sit == self.preset:
            self.checks[key].setChecked(on)  # löst _toggle aus
            return
        self.set_shown(key, on, self.game, sit)

    def _edit_preset(self, key: str) -> None:
        self.preset_box.setCurrentIndex(max(0, self.preset_box.findData(key)))

    def _open_widget_settings(self, key: str) -> None:
        d, tabs = self.widget_dialogs[key]
        d.show()
        d.raise_()
        d.activateWindow()

    def _set_auto_update(self, on: bool) -> None:
        self.cfg["update_auto"] = bool(on)
        self._save()

    def _set_autostart(self, on: bool) -> None:
        if not system.set_autostart(on):
            self.autostart_cb.blockSignals(True)
            self.autostart_cb.setChecked(system.autostart_enabled())
            self.autostart_cb.blockSignals(False)

    def _on_hotkey(self, name: str) -> None:
        if name == "verschieben":
            self.move_btn.toggle()
        elif name == "overlays":
            self.overlays_hidden = not self.overlays_hidden
            self._refresh_visibility()

    def _update_game_label(self, st) -> None:
        if st is not None:
            dot, txt = "#3ddc54", f"{st.sim} läuft"
        else:
            dot, txt = "#5b616b", "LMU / iRacing nicht gestartet"
        if self.overlays_hidden:
            txt += " · Overlays aus (F10)"
        html = f'<b><span style="color:{dot}">●</span> {txt}</b>'
        if self.game_label.text() != html:
            self.game_label.setText(html)

    # -- Einstellungen je Widget --

    def _presets(self, game: str | None = None) -> dict:
        """Voreinstellungen (Situation → Anordnung + Einstellungen) eines Spiels."""
        g = self.cfg.setdefault("spiele", {}).setdefault(game or self.game, {})
        return g.setdefault("presets", {})

    def profile(self, game: str | None = None, sit: str | None = None) -> dict:
        """Eine Voreinstellung: an/aus, Positionen, Größen, Formen und ``einstellungen``."""
        presets = self._presets(game)
        sit = sit or self.preset
        if sit not in presets:
            base = presets.get("rennen") or self._current_layout()
            presets[sit] = copy.deepcopy(base)
        pr = presets[sit]
        pr.setdefault("einstellungen", {})
        return pr

    def _is_live(self, game: str | None, sit: str | None) -> bool:
        return (game or self.game) == self.game and (sit or self.preset) == self.preset

    def _migrate_cfg(self) -> None:
        """Ablage je Spiel und Situation anlegen. Bis 0.8.2 gab es nur eine Ablage für LMU mit
        vier Situationen und einer gemeinsamen Einstellung je Widget: die gilt jetzt als Start
        für alle Situationen; Wiederholung und Garage starten wie „Rennen“ (Garage: alles aus,
        wie im Entwurf), iRacing startet als Kopie von LMU."""
        spiele = self.cfg.setdefault("spiele", {})
        if "lmu" not in spiele:
            einst = {k: dict(v) for k, v in self.cfg.get("widget_einstellungen", {}).items()}
            # Werte aus Boxenfunk 0.6–0.8.0 übernehmen
            st = einst.setdefault("standings", {})
            if "klassen" not in st and self.cfg.get("standings_klassen") == "meine":
                st["klassen"] = "meine"
            if "namen" not in st and self.cfg.get("standings_namen") == "ausblenden":
                st["namen"] = "ausblenden"
            en = einst.setdefault("energie", {})
            if "sicherheit" not in en and "energie_sicherheitsrunden" in self.cfg:
                en["sicherheit"] = self.cfg["energie_sicherheitsrunden"]
            if "bausteine" not in en and self.cfg.get("energie_nachtanken") is False:
                d = options.defaults(self._overlay("energie").OPTIONS)["bausteine"]
                en["bausteine"] = [k for k in d if k != "refuel"]
            old = self.cfg.pop("presets", {}) or {}
            cur = self._current_layout()
            lmu = {}
            for key, _ in PRESETS:
                base = old.get(key) or old.get("rennen") or cur
                pr = copy.deepcopy({k: base.get(k, cur[k]) for k in PRESET_KEYS})
                if key == "garage" and key not in old:
                    pr["an"] = {o.key: False for o in self.overlays}
                pr["einstellungen"] = copy.deepcopy(einst)
                lmu[key] = pr
            spiele["lmu"] = {"presets": lmu}
            self.cfg.pop("widget_einstellungen", None)
        if "iracing" not in spiele:
            spiele["iracing"] = copy.deepcopy(spiele["lmu"])
        for game, _ in GAMES:
            for key, _ in PRESETS:
                self.profile(game, key)

    def widget_opts(self, key: str, game: str | None = None, sit: str | None = None) -> dict:
        o = self._overlay(key)
        saved = self.profile(game, sit)["einstellungen"].get(key, {})
        return options.load(o.OPTIONS, saved)

    def set_widget_opt(
        self, key: str, name: str, value, game: str | None = None, sit: str | None = None
    ) -> None:
        """Eine Einstellung eines Widgets ändern (aus dem Einstellfenster). Gilt für das Spiel und
        die Situation, die im Fenster gewählt sind; läuft gerade genau die, sofort sichtbar."""
        vals = self.widget_opts(key, game, sit)
        vals[name] = value
        self._store_opts(key, vals, game, sit)

    def _store_opts(self, key: str, vals: dict, game: str | None, sit: str | None) -> None:
        o = self._overlay(key)
        self.profile(game, sit)["einstellungen"][key] = options.changed_only(o.OPTIONS, vals)
        if self._is_live(game, sit):
            o.set_opts(options.load(o.OPTIONS, vals))
        save_config(self.cfg_path, self.cfg)

    def reset_widget_opts(self, key: str, game: str | None = None, sit: str | None = None) -> None:
        self._store_opts(key, options.defaults(self._overlay(key).OPTIONS), game, sit)
        d = getattr(self, "widget_dialogs", {}).get(key)
        if d is not None:
            d[0].refresh_controls()

    def copy_widget_opts(self, key: str, game: str | None = None, sit: str | None = None) -> None:
        """Einstellungen dieses Widgets in alle Situationen des Spiels übernehmen."""
        vals = self.widget_opts(key, game, sit)
        for s, _ in PRESETS:
            self._store_opts(key, dict(vals), game, s)

    def is_shown(self, key: str, game: str | None = None, sit: str | None = None) -> bool:
        if self._is_live(game, sit):
            return bool(self.enabled[key])
        return bool(self.profile(game, sit).get("an", {}).get(key, self._overlay(key).default_on))

    def set_shown(
        self, key: str, on: bool, game: str | None = None, sit: str | None = None
    ) -> None:
        """Widget in einer Situation zeigen oder nicht („In dieser Situation zeigen“)."""
        if self._is_live(game, sit):
            if key in getattr(self, "checks", {}):
                self.checks[key].setChecked(on)  # löst _toggle aus
            else:
                self._toggle(key, on)
        else:
            self.profile(game, sit).setdefault("an", {})[key] = bool(on)
            save_config(self.cfg_path, self.cfg)
            self._refresh_start()
        d = getattr(self, "widget_dialogs", {}).get(key)
        if d is not None and hasattr(d[0], "refresh_shown"):
            d[0].refresh_shown()

    def widget_size(self, key: str, game: str | None = None, sit: str | None = None):
        """(Größe, Breite) eines Widgets in einer Voreinstellung."""
        if self._is_live(game, sit):
            o = self._overlay(key)
            return o.scale, o.stretch_w
        pr = self.profile(game, sit)
        o = self._overlay(key)
        scale = float(pr.get("skalen", {}).get(key, o.scale))
        sw = pr.get("strecken", {}).get(key, (o.stretch_w, o.stretch_h))[0]
        return scale, float(sw)

    def set_widget_size(
        self,
        key: str,
        scale: float | None = None,
        width: float | None = None,
        game: str | None = None,
        sit: str | None = None,
    ) -> None:
        """Größe (XS–L) und Breite aus dem Einstellfenster; auf dem Bildschirm weiter per Maus."""
        o = self._overlay(key)
        if self._is_live(game, sit):
            if scale is not None:
                o.set_scale(scale)
            if width is not None:
                o.set_stretch(width, o.stretch_h)
            self._save()
            return
        pr = self.profile(game, sit)
        if scale is not None:
            pr.setdefault("skalen", {})[key] = scale
        if width is not None:
            sh = pr.get("strecken", {}).get(key, (1.0, 1.0))[1]
            pr.setdefault("strecken", {})[key] = [width, sh]
        save_config(self.cfg_path, self.cfg)

    def demo(self, quali: bool = False, game: str = "lmu"):
        """Beispielrennen (oder Quali) für die Vorschau (overlay/demo.py), einmal angelegt."""
        from boxenfunk.model.race_state import SessionKind
        from boxenfunk.overlay.demo import DemoRace

        if self._demo is None:
            self._demo = {}
        key = (quali, game)
        if key not in self._demo:
            kind = SessionKind.QUALI if quali else SessionKind.RENNEN
            self._demo[key] = DemoRace(kind=kind, game=game)
        return self._demo[key]

    def _anim_cfg(self, key: str) -> dict:
        a = dict(ANIM_DEFAULT)
        a.update(self.cfg.get("animation", {}).get(key, {}))
        return a

    def _set_anim(self, key: str) -> None:
        kind, tempo, preview = self.anim_boxes[key]
        art, tmp = kind.currentData(), tempo.currentData()
        self.cfg.setdefault("animation", {})[key] = {"art": art, "tempo": tmp}
        preview.configure(art, tmp)
        self._overlay(key).anim.configure(art, tmp)
        self._save()

    def _set_style(self, _idx: int = 0) -> None:
        key = self.style_box.currentData()
        apply_style(key)
        self.cfg["style"] = key
        for o in self.overlays:
            o.relayout()
            o.update()
        for _kind, _tempo, preview in getattr(self, "anim_boxes", {}).values():
            preview.update()
        for th in getattr(self, "thumbs", {}).values():
            th.update()
        self._save()

    def apply_stream_look(self) -> None:
        """Alles wie im Stream-Bild einrichten: Style design_4, Kopfzeilen, Spalten, Lizenz,
        Schaltblitze und Wetter an und so angeordnet wie im Bild (Standings oben
        links, Inputs unten links, Wetter und Relative unten rechts). Gilt für
        LMU und iRacing in allen Situationen außer Garage."""
        self._save()
        for game, _ in GAMES:
            for sit in STREAM_SITS:
                pr = self.profile(game, sit)
                for key, vals in STREAM_OPTS.items():
                    o = self._overlay(key)
                    cur = self.widget_opts(key, game, sit)
                    cur.update(
                        {k: (list(v) if isinstance(v, list) else v) for k, v in vals.items()}
                    )
                    pr["einstellungen"][key] = options.changed_only(o.OPTIONS, cur)
                an = pr.setdefault("an", {})
                for key in STREAM_ON:
                    an[key] = True
        self._apply_preset(self.preset, self.game)
        pos = self._stream_positions()
        if pos:
            for game, _ in GAMES:
                for sit in STREAM_SITS:
                    self.profile(game, sit).setdefault("positionen", {}).update(pos)
            self._apply_preset(self.preset, self.game)
        box = getattr(self, "style_box", None)
        if box is not None and box.findData(STREAM_STYLE) >= 0:
            box.setCurrentIndex(box.findData(STREAM_STYLE))  # löst _set_style aus
        apply_style(STREAM_STYLE)
        self.cfg["style"] = STREAM_STYLE
        for o in self.overlays:
            o.relayout()
            o.update()
        self._save()
        if hasattr(self, "move_btn"):
            self._refresh_visibility()
        self._refresh_start()

    def _stream_positions(self) -> dict:
        """Plätze wie im Stream-Bild, passend zur Bildschirmgröße und Widget-Größe."""
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return {}
        g = screen.availableGeometry()
        m = int(min(g.width(), g.height()) * 0.015)
        for o in self.overlays:
            o.relayout()
        size = {o.key: (o.width(), o.height()) for o in self.overlays}
        x0, y0, x1, y1 = g.x() + m, g.y() + m, g.x() + g.width() - m, g.y() + g.height() - m
        _, ih = size["inputs"]
        rw, rh = size["relative"]
        ww, wh = size["wetter"]
        return {
            "standings": [x0, y0],
            "inputs": [x0, y1 - ih],
            "relative": [x1 - rw, y1 - rh],
            "wetter": [x1 - ww, y1 - rh - m - wh],
        }

    def _toggle(self, key: str, on: bool) -> None:
        self.enabled[key] = on
        self._save()
        self._refresh_visibility()
        self._refresh_start()

    def _current_layout(self) -> dict:
        return {
            "an": dict(self.enabled),
            "positionen": {o.key: self._pos_of(o) for o in self.overlays},
            "skalen": {o.key: o.scale for o in self.overlays},
            "strecken": {o.key: [o.stretch_w, o.stretch_h] for o in self.overlays},
        }

    def _overlay(self, key: str) -> Overlay:
        return next(o for o in self.overlays if o.key == key)

    def _apply_preset(self, key: str, game: str | None = None) -> None:
        """Voreinstellung laden (an/aus, Position, Größe, Form und Einstellungen der Widgets)."""
        self.game = game or self.game
        pr = self.profile(self.game, key)
        for o in self.overlays:
            o.set_opts(options.load(o.OPTIONS, pr["einstellungen"].get(o.key, {})))
            if o.key in pr.get("skalen", {}):
                o.set_scale(float(pr["skalen"][o.key]))
            sw, sh = pr.get("strecken", {}).get(o.key, (o.stretch_w, o.stretch_h))
            o.set_stretch(float(sw), float(sh))
            if o.key in pr.get("positionen", {}):
                x, y = pr["positionen"][o.key]
                self._move_visible(o, int(x), int(y))
            self.enabled[o.key] = bool(pr.get("an", {}).get(o.key, self.enabled[o.key]))
        for k, cb in getattr(self, "checks", {}).items():
            cb.blockSignals(True)
            cb.setChecked(self.enabled[k])
            cb.blockSignals(False)
        self.preset = key
        self._refresh_start()
        if hasattr(self, "move_btn"):
            self._refresh_visibility()

    def _switch_preset(self, key: str, game: str | None = None) -> None:
        game = game or self.game
        if key == self.preset and game == self.game:
            return
        self._save()  # bisherige Anordnung sichern
        self._apply_preset(key, game)
        self._save()

    def _set_preset_mode(self, _idx: int = 0) -> None:
        self.preset_mode = self.preset_box.currentData()
        if self.preset_mode != "auto":
            self._switch_preset(self.preset_mode)
        elif self.state is not None:
            self._switch_preset(situation_of(self.state), game_of(self.state))
        self._refresh_start()

    def _set_spectate(self, _idx: int = 0) -> None:
        self.teamcar.manual = self.spec_box.currentData()

    def _refresh_spectate_list(self, st) -> None:
        """Autoliste fürs Zuschauen aktuell halten (ohne die Auswahl zu verlieren)."""
        items = [(c.car_id, car_label(c)) for c in sorted(st.cars, key=lambda c: c.position)]
        if items == self._spec_items or self.spec_box.view().isVisible():
            return
        self._spec_items = items
        keep = self.spec_box.currentData()
        self.spec_box.blockSignals(True)
        self.spec_box.clear()
        self.spec_box.addItem("Meinem Teamauto (automatisch)", None)
        for cid, label in items:
            self.spec_box.addItem(label, cid)
        idx = self.spec_box.findData(keep) if keep is not None else 0
        self.spec_box.setCurrentIndex(max(0, idx))
        self.spec_box.blockSignals(False)
        self._set_spectate()

    def _set_classes(self, key: str) -> None:
        """Standings: alle Klassen oder nur meine (Kurzweg, wie früher)."""
        self.set_widget_opt("standings", "klassen", key)
        d = getattr(self, "widget_dialogs", {}).get("standings")
        if d is not None:
            d[0].refresh_controls()

    def _reset_columns(self) -> None:
        self.overlays[0].reset_columns()
        d = getattr(self, "widget_dialogs", {}).get("standings")
        if d is not None:
            d[0].preview.col_widths = self.overlays[0].col_widths
            d[0].preview.relayout()
            d[0].step(advance=False)
        self._save()

    def _toggle_move(self, on: bool) -> None:
        self.move_btn.setText("Fertig – Positionen festsetzen" if on else "Overlay verschieben")
        for o in self.overlays:
            o.set_locked(not on)
        self._refresh_visibility()
        if not on:
            self._save()

    # -- Update --

    def _check_update_background(self) -> None:
        """Beim Start leise nachsehen, ob es eine neuere Version gibt (ohne das Fenster zu blockieren)."""

        def work() -> None:
            try:
                rel = updater.latest_release()
            except Exception:
                return
            if rel and updater.is_newer(rel.version, __version__):
                self._found_release = rel

        threading.Thread(target=work, daemon=True).start()

    def _update_clicked(self) -> None:
        self.update_btn.setText("Suche …")
        QApplication.processEvents()
        try:
            rel = updater.latest_release()
        except Exception as e:
            self.update_btn.setText("Nach Update suchen")
            QMessageBox.warning(self.window, "Update", f"GitHub nicht erreichbar:\n{e}")
            return
        self.update_btn.setText("Nach Update suchen")
        if rel is None or not updater.is_newer(rel.version, __version__):
            QMessageBox.information(
                self.window, "Update", f"Du hast schon die neueste Version ({__version__})."
            )
            return
        if not updater.can_self_update():
            QMessageBox.information(
                self.window, "Update", f"Version {rel.version} gibt es hier:\n{rel.page}"
            )
            return
        ok = QMessageBox.question(
            self.window,
            "Update",
            f"Version {rel.version} ist da (du hast {__version__}).\n\n"
            "Jetzt herunterladen und Boxenfunk neu starten?\nDeine Einstellungen bleiben erhalten.",
        )
        if ok != QMessageBox.StandardButton.Yes:
            return
        target = Path(sys.executable).resolve().with_name("Boxenfunk.neu.exe")

        def progress(done: int, total: int) -> None:
            pct = f" {done * 100 // total} %" if total else ""
            self.update_btn.setText(f"Lade herunter …{pct}")
            QApplication.processEvents()

        try:
            updater.download(rel, target, progress)
            updater.install_and_restart(target)
        except Exception as e:
            self.update_btn.setText("Nach Update suchen")
            QMessageBox.warning(self.window, "Update", f"Update fehlgeschlagen:\n{e}")
            return
        QApplication.quit()

    def _open_logos(self) -> None:
        self.logo_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.logo_dir)))

    def _save(self) -> None:
        self.cfg["positionen"] = {o.key: self._pos_of(o) for o in self.overlays}
        self.cfg["skalen"] = {o.key: o.scale for o in self.overlays}
        self.cfg["strecken"] = {o.key: [o.stretch_w, o.stretch_h] for o in self.overlays}
        self.cfg["an"] = dict(self.enabled)
        self.cfg["standings_spalten"] = dict(self.overlays[0].col_widths)
        self.cfg["teamauto"] = self.teamcar.to_cfg()
        if hasattr(self, "preset"):
            self.profile().update({k: copy.deepcopy(self.cfg[k]) for k in PRESET_KEYS})
            self.cfg["preset_zuletzt"] = self.preset
            self.cfg["spiel_zuletzt"] = self.game
        save_config(self.cfg_path, self.cfg)

    def _refresh_visibility(self) -> None:
        moving = self.move_btn.isChecked()
        hidden = getattr(self, "overlays_hidden", False) and not moving
        for o in self.overlays:
            cur = getattr(self, "state", None)
            spectating = cur is not None and cur.spectating
            show = (
                self.enabled[o.key]
                and not hidden
                and (moving or (self.has_data and not (spectating and o.needs_driver)))
            )
            if show and not o.isVisible():
                o.show()
            elif not show and o.isVisible():
                o.hide()

    # -- Datenschleife --

    def _guard(self, what: str, fn, *args) -> bool:
        """``fn`` ausführen. Ein Fehler darin hält den Rest nicht auf, er landet im Protokoll
        (dieselbe Meldung nur einmal, die Schleife läuft zehnmal pro Sekunde)."""
        try:
            fn(*args)
        except Exception as e:
            msg = f"{type(e).__name__}: {e}"
            if self._last_errors.get(what) != msg:
                self._last_errors[what] = msg
                log.exception("Fehler in „%s“", what)
            return False
        self._last_errors.pop(what, None)
        return True

    def _update_state(self, st) -> None:
        self.teamcar.apply(st)
        if self.teamcar.changed:
            self.teamcar.changed = False
            self._save()
        self.tracker.update(st)

    def _update_pitloss(self, st) -> None:
        self.pitloss.update(st)
        if self.pitloss.changed:
            self.pitloss.changed = False
            save_config(self.pitloss_path, self.pitloss.to_cfg())

    def _update_stints(self, st) -> None:
        self.stints.update(st)
        if self.stints.changed:
            self.stints.changed = False
            save_config(self.stints_path, self.stints.to_cfg())

    def tick(self) -> None:
        st, failed = None, ""
        try:
            st = self.source.poll()
            self._last_errors.pop("Lesen", None)
        except Exception as e:  # Overlay soll bei Lesefehlern nicht abstürzen
            failed = f"Fehler beim Lesen: {e}"
            if self._last_errors.get("Lesen") != failed:
                self._last_errors["Lesen"] = failed
                log.exception("Fehler beim Lesen der Spieldaten")
        if st is not None:
            self._guard("Auswertung", self._update_state, st)
            self._guard("Boxenverlust", self._update_pitloss, st)
            self._guard("Stints", self._update_stints, st)
            self._guard("Renningenieur", self.engineer.update, st)
            self._refresh_spectate_list(st)
            if self.preset_mode == "auto":
                self._switch_preset(situation_of(st), game_of(st))
            else:
                self._switch_preset(self.preset_mode, game_of(st))
        self.state = st
        self.has_data = st is not None
        for o in self.overlays:
            if self.enabled[o.key]:
                self._guard(o.title, o.set_data, st, self.tracker if st is not None else None)
        self._refresh_visibility()
        self.status.setText(failed or getattr(self.source, "status", ""))
        self._update_game_label(st)
        if self.recording.running:
            self.rec_label.setText(self.recording.status())
        if self._found_release is not None and not self.update_btn.text().startswith(
            ("Lade", "Suche")
        ):
            self.update_btn.setText(
                f"Update auf Version {self._found_release.version} installieren"
            )

    def tick_fast(self) -> None:
        st = self.state
        if st is None or st.player is None:
            return
        try:
            new = self.source.poll_inputs(st.player)
        except Exception:
            return
        if not new:
            return
        for o in self.overlays:
            if o.fast and self.enabled[o.key] and o.isVisible():
                self._guard(o.title, o.on_data)
                o.update()

    def show(self) -> None:
        self.window.show()
        self._refresh_visibility()

    def bring_to_front(self) -> None:
        """Startfenster zeigen (Symbol neben der Uhr, zweiter Start von Boxenfunk)."""
        w = self.window
        w.setWindowState(w.windowState() & ~Qt.WindowState.WindowMinimized)
        w.show()
        w.raise_()
        w.activateWindow()

    def recording_folders(self) -> list[Path]:
        fixed = self.recording._fixed_folder
        if fixed is not None:
            return [fixed]
        return [self.recording._default_folder(s) for s in ("LMU", "iRacing")]

    def open_engineer(self) -> None:
        from boxenfunk.overlay.renningenieur import EngineerDialog

        if self.engineer_dialog is None:
            self.engineer_dialog = EngineerDialog(self, self.window)
        self.engineer_dialog.refresh()
        self.engineer_dialog.show()
        self.engineer_dialog.raise_()
        self.engineer_dialog.activateWindow()

    def _open_log(self) -> None:
        """Ordner mit Einstellungen und Fehlerprotokoll öffnen."""
        self.cfg_path.parent.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.cfg_path.parent)))

    # -- Aufnahme (eingebauter LMU-Recorder) --

    def _toggle_recording(self, on: bool) -> None:
        if on:
            # Das Spiel aufnehmen, das gerade läuft (sonst das zuletzt gelaufene bzw. LMU)
            ok, msg = self.recording.start(getattr(self.source, "sim", None))
            if not ok:
                self.rec_btn.blockSignals(True)
                self.rec_btn.setChecked(False)
                self.rec_btn.blockSignals(False)
            self.rec_label.setText(msg)
        else:
            self.rec_label.setText(self.recording.stop())
        self.rec_btn.setText(
            "■ Aufnahme beenden" if self.recording.running else "● Aufnahme starten"
        )

    def _open_recordings(self) -> None:
        self.recording.folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.recording.folder)))

    def close(self) -> None:
        if self.recording.running:
            self.recording.stop()
        if self.engineer_dialog is not None:
            self.engineer_dialog.stop()
        self.timer.stop()
        self.fast_timer.stop()
        self.hotkeys.stop()
        self._save()
        for o in self.overlays:
            o.close()


def make_source(replay: str | None, speed: float, skip_to_race: bool):
    if replay:
        from boxenfunk.adapters.sources import ReplaySource

        return ReplaySource(Path(replay), speed=speed, skip_to_race=skip_to_race)
    from boxenfunk.adapters.sources import AutoLiveSource

    # LMU und iRacing: es gilt das Spiel, das gerade läuft
    return AutoLiveSource()


class Aufnahme:
    """Der Recorder als Knopf im Prototyp: läuft in einem eigenen Hintergrund-Faden.

    Nimmt das Spiel auf, das gerade läuft (LMU oder iRacing). Schreibt in denselben Ordner wie
    der eigenständige Recorder (``Boxenfunk-Aufnahmen`` bzw. ``Boxenfunk-Aufnahmen-iRacing``
    neben der exe), im selben Format. Liest den Spielspeicher getrennt von den Overlays.
    """

    def __init__(self, factory=None, folder: Path | None = None) -> None:
        self._fixed_folder = folder
        self.folder = folder or self._default_folder("LMU")
        self._factory = factory or self._default_factory
        self.sim = "LMU"
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._rec = None
        self.last_log = ""

    @staticmethod
    def _default_folder(sim: str) -> Path:
        if sim == "iRacing":
            from boxenfunk.recorder.iracing_recorder import default_folder
        else:
            from boxenfunk.recorder.recorder import default_folder
        return default_folder()

    def _default_factory(self, folder: Path, log):
        if self.sim == "iRacing":
            from boxenfunk.adapters.iracing.sdk import IRacingSource
            from boxenfunk.recorder.iracing_recorder import IRacingRecorder

            return IRacingRecorder(IRacingSource(), folder, log=log)
        from boxenfunk.adapters.lmu.shm import LmuSharedMemory
        from boxenfunk.recorder.recorder import Recorder

        return Recorder(LmuSharedMemory(), folder, log=log)

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _log(self, msg: str) -> None:
        self.last_log = msg

    def start(self, sim: str | None = None) -> tuple[bool, str]:
        if self.running:
            return True, "Aufnahme läuft schon"
        self.sim = sim or self.sim
        self.folder = self._fixed_folder or self._default_folder(self.sim)
        try:
            self._rec = self._factory(self.folder, self._log)
        except Exception as e:
            return False, f"Aufnahme konnte nicht starten: {e}"
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._rec.run, kwargs={"stop": self._stop}, daemon=True
        )
        self._thread.start()
        return True, f"Aufnahme {self.sim} läuft · Ordner: {self.folder}"

    def stop(self) -> str:
        if self._thread is None:
            return ""
        self._stop.set()
        self._thread.join(timeout=5)
        frames = self._rec.frames if self._rec else 0
        self._thread = None
        return f"Aufnahme beendet · {frames} Messpunkte gespeichert in {self.folder}"

    def status(self) -> str:
        frames = self._rec.frames if self._rec else 0
        if frames == 0:
            return "● Aufnahme bereit · wartet, bis du auf der Strecke bist"
        return f"● Aufnahme läuft · {frames} Messpunkte"
