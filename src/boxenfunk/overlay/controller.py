"""Steuerung des Prototyps: Datenquelle abfragen, Overlays füttern, Startfenster, Einstellungen.

Startfenster (vereinfacht nach dem Muster „Grundriss A“): Status, Widgets an/aus, Größe,
„Overlays verschieben“. Positionen und Auswahl werden gespeichert und beim nächsten Start geladen.
"""

from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from boxenfunk import __version__, updater
from boxenfunk.core.teamcar import TeamCar, car_label
from boxenfunk.core.tracker import SessionTracker
from boxenfunk.overlay import style as style_mod
from boxenfunk.overlay.anim import DEFAULT as ANIM_DEFAULT
from boxenfunk.overlay.anim import KINDS as ANIM_KINDS
from boxenfunk.overlay.anim import TEMPOS as ANIM_TEMPOS
from boxenfunk.overlay.anim_preview import AnimPreview
from boxenfunk.overlay.base import Overlay
from boxenfunk.overlay.style import ORDER as STYLE_ORDER
from boxenfunk.overlay.style import STYLES, apply_style
from boxenfunk.overlay.widgets import (
    DeltaOverlay,
    EnergyOverlay,
    FlagsOverlay,
    FuelCalcOverlay,
    InputsOverlay,
    Logos,
    RelativeOverlay,
    StandingsOverlay,
    TyresOverlay,
)

# Voreinstellungen je Spielsituation: welche Widgets an sind, Position, Größe und Form
PRESETS = (
    ("training", "Training"),
    ("quali", "Quali"),
    ("rennen", "Rennen"),
    ("zuschauen", "Zuschauen (Teamauto)"),
)
PRESET_KEYS = ("an", "positionen", "skalen", "strecken")
# Widgets mit Reiter „Animation“ (Positionswechsel)
ANIM_WIDGETS = {"standings": "Standings", "relative": "Relative"}


def situation_of(st) -> str:
    """Welche Voreinstellung gerade passt."""
    from boxenfunk.model.race_state import SessionKind

    if st.spectating:
        return "zuschauen"
    return {SessionKind.QUALI: "quali", SessionKind.RENNEN: "rennen"}.get(
        st.session_kind, "training"
    )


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
}

CONTROL_STYLE = """
QWidget { background:#1b1d21; color:#e9ecf1; font-family:'Segoe UI',sans-serif; font-size:13px; }
QLabel#title { font-size:18px; font-weight:600; }
QLabel#status { background:#23262c; border:1px solid #3a3f48; border-radius:4px; padding:6px 8px; }
QLabel#hint { color:#9aa3b0; font-size:12px; }
QPushButton { background:#2c3038; border:1px solid #3a3f48; border-radius:4px; padding:6px 12px; }
QPushButton:checked { background:#4a6fb3; border-color:#4a6fb3; }
QPushButton:hover { border-color:#6f9fd6; }
QCheckBox { spacing:8px; padding:3px 0; }
QTabWidget::pane { border:1px solid #3a3f48; border-radius:4px; top:-1px; }
QTabBar::tab { background:#23262c; border:1px solid #3a3f48; padding:6px 14px; margin-right:2px;
  border-top-left-radius:4px; border-top-right-radius:4px; }
QTabBar::tab:selected { background:#2c3038; border-bottom-color:#2c3038; color:#ffffff; }
QGroupBox { border:1px solid #3a3f48; border-radius:4px; margin-top:12px; padding:8px; }
QGroupBox::title { subcontrol-origin:margin; left:8px; padding:0 4px; font-weight:600; }
"""


def app_dir() -> Path:
    """Ordner der exe (bzw. aktueller Ordner beim Entwickeln)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd()


def config_path() -> Path:
    base = os.environ.get("APPDATA")
    root = Path(base) / "Boxenfunk" if base else Path.home() / ".config" / "boxenfunk"
    return root / "prototyp.json"


def load_config(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_config(path: Path, cfg: dict[str, Any]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    except OSError:
        pass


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
        ]
        # Gestreckte Breite/Höhe je Widget (im Verschiebe-Modus an den Kanten ziehen)
        for o in self.overlays:
            sw, sh = self.cfg.get("strecken", {}).get(o.key, (1.0, 1.0))
            o.set_stretch(float(sw), float(sh))
        stand = self.overlays[0]
        stand.only_my_class = self.cfg.get("standings_klassen") == "meine"
        # Spaltenbreiten (Bleistift im Verschiebe-Modus) und lange Namen
        stand.col_widths = {
            k: float(v)
            for k, v in self.cfg.get("standings_spalten", {}).items()
            if k in stand.DEFAULT_W
        }
        stand.name_mode = (
            "ausblenden" if self.cfg.get("standings_namen") == "ausblenden" else "kuerzen"
        )
        stand.relayout()
        for key in ANIM_WIDGETS:
            a = self._anim_cfg(key)
            self._overlay(key).anim.configure(a["art"], a["tempo"])
        self.enabled = {o.key: self.cfg.get("an", {}).get(o.key, True) for o in self.overlays}
        energy = self._overlay("energie")
        energy.show_refuel = bool(self.cfg.get("energie_nachtanken", True))
        energy.safety_laps = int(self.cfg.get("energie_sicherheitsrunden", 1))
        self.has_data = False
        self._place_overlays()
        # Voreinstellungen: beim ersten Start mit der bisherigen Anordnung füllen
        presets = self.cfg.setdefault("presets", {})
        for key, _ in PRESETS:
            presets.setdefault(key, self._current_layout())
        self.preset_mode = "auto"  # oder ein fester Schlüssel zum Bearbeiten
        self.preset = self.cfg.get("preset_zuletzt", "rennen")
        self._apply_preset(self.preset)
        for o in self.overlays:
            o.moved.connect(self._save)
        self._found_release = None
        self.window = self._build_window()
        if check_updates:
            self._check_update_background()
        self.state = None
        # Ganzes Feld 10-mal pro Sekunde, eigene Eingaben (Input-Graph, Delta) 60-mal
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(100)
        self.fast_timer = QTimer(self)
        self.fast_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.fast_timer.timeout.connect(self.tick_fast)
        self.fast_timer.start(16)

    # -- Fenster --

    def _place_overlays(self) -> None:
        screen = QGuiApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else None
        saved = self.cfg.get("positionen", {})
        for o in self.overlays:
            o.relayout()
            if o.key in saved:
                x, y = saved[o.key]
            elif geo is not None:
                fx, fy = DEFAULT_POS.get(o.key, (0.1, 0.1))
                x, y = geo.x() + int(geo.width() * fx), geo.y() + int(geo.height() * fy)
            else:
                x, y = 100, 100
            o.move(int(x), int(y))

    def _build_window(self) -> QWidget:
        w = QWidget()
        w.setObjectName("control")
        w.setWindowTitle(f"Boxenfunk {__version__} – Prototyp")
        w.setStyleSheet(CONTROL_STYLE)
        outer = QVBoxLayout(w)
        title = QLabel("Boxenfunk – Prototyp für Le Mans Ultimate")
        title.setObjectName("title")
        outer.addWidget(title)
        self.status = QLabel("Starte …")
        self.status.setObjectName("status")
        outer.addWidget(self.status)
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs, 1)
        page = QWidget()
        lay = QVBoxLayout(page)
        self.tabs.addTab(page, "Allgemein")
        self.tabs.addTab(self._build_anim_tab(), "Animation")

        # Style: Farben und Schrift für alle Overlays (Entwürfe aus dem Design-Thread)
        style_row = QHBoxLayout()
        style_row.addWidget(QLabel("Style"))
        self.style_box = QComboBox()
        for key in STYLE_ORDER:
            st = STYLES[key]
            self.style_box.addItem(f"{st.name} – {st.hint}", key)
        self.style_box.setCurrentIndex(max(0, self.style_box.findData(style_mod.current.key)))
        self.style_box.currentIndexChanged.connect(self._set_style)
        style_row.addWidget(self.style_box, 1)
        lay.addLayout(style_row)

        # Voreinstellung je Situation: automatisch passend oder fest zum Bearbeiten
        pre_row = QHBoxLayout()
        pre_row.addWidget(QLabel("Voreinstellung"))
        self.preset_box = QComboBox()
        self.preset_box.addItem("Automatisch (passend zur Situation)", "auto")
        for key, label in PRESETS:
            self.preset_box.addItem(f"{label} bearbeiten", key)
        self.preset_box.currentIndexChanged.connect(self._set_preset_mode)
        pre_row.addWidget(self.preset_box, 1)
        lay.addLayout(pre_row)
        self.preset_label = QLabel(f"Aktiv: {dict(PRESETS)[self.preset]}")
        self.preset_label.setObjectName("hint")
        lay.addWidget(self.preset_label)

        lay.addWidget(QLabel("Widgets (gelten für die aktive Voreinstellung)"))
        self.checks: dict[str, QCheckBox] = {}
        for o in self.overlays:
            cb = QCheckBox(o.title.replace("&", "&&"))
            cb.setChecked(self.enabled[o.key])
            cb.toggled.connect(lambda on, k=o.key: self._toggle(k, on))
            self.checks[o.key] = cb
            lay.addWidget(cb)

        # Einstellungen VE & Sprit
        ve_row = QHBoxLayout()
        self.refuel_cb = QCheckBox("VE & Sprit: Nachtanken bis zum Ende zeigen")
        self.refuel_cb.setChecked(self._overlay("energie").show_refuel)
        self.refuel_cb.toggled.connect(lambda _on: self._set_refuel())
        ve_row.addWidget(self.refuel_cb, 1)
        ve_row.addWidget(QLabel("Sicherheit +"))
        self.safety_box = QSpinBox()
        self.safety_box.setRange(0, 5)
        self.safety_box.setValue(self._overlay("energie").safety_laps)
        self.safety_box.setSuffix(" Rd")
        self.safety_box.valueChanged.connect(lambda _v: self._set_refuel())
        ve_row.addWidget(self.safety_box)
        lay.addLayout(ve_row)

        cls_row = QHBoxLayout()
        cls_row.addWidget(QLabel("Standings zeigen"))
        cls_grp = QButtonGroup(w)
        cur_cls = self.cfg.get("standings_klassen", "alle")
        for key, label in (("alle", "Alle Klassen"), ("meine", "Nur meine Klasse")):
            b = QPushButton(label)
            b.setCheckable(True)
            b.setChecked(key == cur_cls)
            b.clicked.connect(lambda _=False, k=key: self._set_classes(k))
            cls_grp.addButton(b)
            cls_row.addWidget(b)
        cls_row.addStretch(1)
        lay.addLayout(cls_row)

        # Standings: lange Namen und Spaltenbreiten
        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("Zu lange Namen"))
        self.name_box = QComboBox()
        self.name_box.addItem("Vorname abkürzen (M. Mustermann)", "kuerzen")
        self.name_box.addItem("Weich ausblenden", "ausblenden")
        self.name_box.setCurrentIndex(self.name_box.findData(self.overlays[0].name_mode))
        self.name_box.currentIndexChanged.connect(self._set_name_mode)
        name_row.addWidget(self.name_box, 1)
        reset_btn = QPushButton("Spaltenbreiten zurücksetzen")
        reset_btn.clicked.connect(self._reset_columns)
        name_row.addWidget(reset_btn)
        lay.addLayout(name_row)

        # Zuschauen (Teamkollege fährt): welchem Auto die Overlays folgen
        spec_row = QHBoxLayout()
        spec_row.addWidget(QLabel("Beim Zuschauen folgen"))
        self.spec_box = QComboBox()
        self.spec_box.addItem("Meinem Teamauto (automatisch)", None)
        self.spec_box.currentIndexChanged.connect(self._set_spectate)
        self._spec_items: list[tuple[str, str]] = []
        spec_row.addWidget(self.spec_box, 1)
        lay.addLayout(spec_row)

        self.move_btn = QPushButton("Overlays verschieben")
        self.move_btn.setCheckable(True)
        self.move_btn.toggled.connect(self._toggle_move)
        lay.addWidget(self.move_btn)

        rec_row = QHBoxLayout()
        self.rec_btn = QPushButton("● Aufnahme starten")
        self.rec_btn.setCheckable(True)
        self.rec_btn.toggled.connect(self._toggle_recording)
        rec_row.addWidget(self.rec_btn, 1)
        rec_dir_btn = QPushButton("Aufnahmen-Ordner öffnen")
        rec_dir_btn.clicked.connect(self._open_recordings)
        rec_row.addWidget(rec_dir_btn)
        lay.addLayout(rec_row)
        self.rec_label = QLabel("")
        self.rec_label.setObjectName("hint")
        lay.addWidget(self.rec_label)

        self.update_btn = QPushButton("Nach Update suchen")
        self.update_btn.clicked.connect(self._update_clicked)
        lay.addWidget(self.update_btn)

        logo_btn = QPushButton("Logo-Ordner öffnen")
        logo_btn.clicked.connect(self._open_logos)
        lay.addWidget(logo_btn)

        hint = QLabel(
            "LMU im Modus „Rahmenloses Fenster“ (Borderless) starten, sonst liegen die Overlays "
            "hinter dem Spiel.\n„Overlays verschieben“ drücken, Widgets mit der Maus ziehen und an "
            "der gelben Ecke unten rechts größer oder kleiner ziehen. Nochmal drücken zum Festsetzen. Im Rennen klickt man durch die Overlays hindurch.\n"
            "Spaltenbreiten der Standings: im Verschiebe-Modus auf den Bleistift oben rechts "
            "klicken, dann die gestrichelten Linien mit gedrückter Maustaste ziehen.\n"
            "Dieses Fenster schließen = Boxenfunk beenden."
        )
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        w.resize(480, 700)
        return w

    # -- Reiter Animation (Positionswechsel in Standings und Relative) --

    def _anim_cfg(self, key: str) -> dict:
        a = dict(ANIM_DEFAULT)
        a.update(self.cfg.get("animation", {}).get(key, {}))
        return a

    def _build_anim_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        intro = QLabel(
            "Wie die Zeilen ihre Plätze tauschen, wenn jemand überholt. Die Vorschau zeigt "
            "die Auswahl sofort."
        )
        intro.setObjectName("hint")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        self.anim_boxes: dict[str, tuple[QComboBox, QComboBox, AnimPreview]] = {}
        for key, label in ANIM_WIDGETS.items():
            grp = QGroupBox(label)
            g = QVBoxLayout(grp)
            row = QHBoxLayout()
            row.addWidget(QLabel("Art"))
            kind = QComboBox()
            for k, name in ANIM_KINDS:
                kind.addItem(name, k)
            row.addWidget(kind, 1)
            row.addWidget(QLabel("Tempo"))
            tempo = QComboBox()
            for k, name in ANIM_TEMPOS:
                tempo.addItem(name, k)
            row.addWidget(tempo)
            g.addLayout(row)
            preview = AnimPreview(key)
            g.addWidget(preview)
            lay.addWidget(grp)
            a = self._anim_cfg(key)
            kind.setCurrentIndex(max(0, kind.findData(a["art"])))
            tempo.setCurrentIndex(max(0, tempo.findData(a["tempo"])))
            preview.configure(a["art"], a["tempo"])
            kind.currentIndexChanged.connect(lambda _i, k=key: self._set_anim(k))
            tempo.currentIndexChanged.connect(lambda _i, k=key: self._set_anim(k))
            self.anim_boxes[key] = (kind, tempo, preview)
        lay.addStretch(1)
        return page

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
        self._save()

    def _toggle(self, key: str, on: bool) -> None:
        self.enabled[key] = on
        self._save()
        self._refresh_visibility()

    def _current_layout(self) -> dict:
        return {
            "an": dict(self.enabled),
            "positionen": {o.key: [o.x(), o.y()] for o in self.overlays},
            "skalen": {o.key: o.scale for o in self.overlays},
            "strecken": {o.key: [o.stretch_w, o.stretch_h] for o in self.overlays},
        }

    def _overlay(self, key: str) -> Overlay:
        return next(o for o in self.overlays if o.key == key)

    def _apply_preset(self, key: str) -> None:
        """Anordnung einer Voreinstellung laden (an/aus, Position, Größe, Form)."""
        pr = self.cfg.get("presets", {}).get(key, {})
        for o in self.overlays:
            if o.key in pr.get("skalen", {}):
                o.set_scale(float(pr["skalen"][o.key]))
            sw, sh = pr.get("strecken", {}).get(o.key, (o.stretch_w, o.stretch_h))
            o.set_stretch(float(sw), float(sh))
            if o.key in pr.get("positionen", {}):
                x, y = pr["positionen"][o.key]
                o.move(int(x), int(y))
            self.enabled[o.key] = bool(pr.get("an", {}).get(o.key, self.enabled[o.key]))
        for k, cb in getattr(self, "checks", {}).items():
            cb.blockSignals(True)
            cb.setChecked(self.enabled[k])
            cb.blockSignals(False)
        self.preset = key
        if hasattr(self, "preset_label"):
            self.preset_label.setText(f"Aktiv: {dict(PRESETS)[key]}")
        if hasattr(self, "move_btn"):
            self._refresh_visibility()

    def _switch_preset(self, key: str) -> None:
        if key == self.preset:
            return
        self._save()  # bisherige Anordnung sichern
        self._apply_preset(key)
        self._save()

    def _set_preset_mode(self, _idx: int = 0) -> None:
        self.preset_mode = self.preset_box.currentData()
        if self.preset_mode != "auto":
            self._switch_preset(self.preset_mode)
        elif self.state is not None:
            self._switch_preset(situation_of(self.state))

    def _set_refuel(self) -> None:
        e = self._overlay("energie")
        e.show_refuel = self.refuel_cb.isChecked()
        e.safety_laps = self.safety_box.value()
        self.cfg["energie_nachtanken"] = e.show_refuel
        self.cfg["energie_sicherheitsrunden"] = e.safety_laps
        self._save()
        e.on_data()
        e.relayout()
        e.update()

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
        self.cfg["standings_klassen"] = key
        st = self.overlays[0]
        st.only_my_class = key == "meine"
        st.set_data(st.state, st.tracker)
        self._save()

    def _set_name_mode(self, _idx: int = 0) -> None:
        st = self.overlays[0]
        st.name_mode = self.name_box.currentData()
        self.cfg["standings_namen"] = st.name_mode
        st.update()
        self._save()

    def _reset_columns(self) -> None:
        self.overlays[0].reset_columns()
        self._save()

    def _toggle_move(self, on: bool) -> None:
        self.move_btn.setText("Fertig – Positionen festsetzen" if on else "Overlays verschieben")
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
        self.cfg["positionen"] = {o.key: [o.x(), o.y()] for o in self.overlays}
        self.cfg["skalen"] = {o.key: o.scale for o in self.overlays}
        self.cfg["strecken"] = {o.key: [o.stretch_w, o.stretch_h] for o in self.overlays}
        self.cfg["an"] = dict(self.enabled)
        self.cfg["standings_spalten"] = dict(self.overlays[0].col_widths)
        self.cfg["teamauto"] = self.teamcar.to_cfg()
        if hasattr(self, "preset"):
            self.cfg.setdefault("presets", {})[self.preset] = {k: self.cfg[k] for k in PRESET_KEYS}
            self.cfg["preset_zuletzt"] = self.preset
        save_config(self.cfg_path, self.cfg)

    def _refresh_visibility(self) -> None:
        moving = self.move_btn.isChecked()
        for o in self.overlays:
            cur = getattr(self, "state", None)
            spectating = cur is not None and cur.spectating
            show = self.enabled[o.key] and (
                moving or (self.has_data and not (spectating and o.needs_driver))
            )
            if show and not o.isVisible():
                o.show()
            elif not show and o.isVisible():
                o.hide()

    # -- Datenschleife --

    def tick(self) -> None:
        try:
            st = self.source.poll()
        except Exception as e:  # Overlay soll bei Lesefehlern nicht abstürzen
            st = None
            self.status.setText(f"Fehler beim Lesen: {e}")
        if st is not None:
            st = self.teamcar.apply(st)
            if self.teamcar.changed:
                self.teamcar.changed = False
                self._save()
            self.tracker.update(st)
            self._refresh_spectate_list(st)
            if self.preset_mode == "auto":
                self._switch_preset(situation_of(st))
        self.state = st
        self.has_data = st is not None
        for o in self.overlays:
            if self.enabled[o.key]:
                o.set_data(st, self.tracker if st is not None else None)
        self._refresh_visibility()
        self.status.setText(getattr(self.source, "status", ""))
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
                o.on_data()
                o.update()

    def show(self) -> None:
        self.window.show()
        self._refresh_visibility()

    # -- Aufnahme (eingebauter LMU-Recorder) --

    def _toggle_recording(self, on: bool) -> None:
        if on:
            ok, msg = self.recording.start()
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
        self.timer.stop()
        self.fast_timer.stop()
        self._save()
        for o in self.overlays:
            o.close()


def make_source(replay: str | None, speed: float, skip_to_race: bool):
    if replay:
        from boxenfunk.adapters.sources import ReplaySource

        return ReplaySource(Path(replay), speed=speed, skip_to_race=skip_to_race)
    from boxenfunk.adapters.sources import LmuLiveSource

    return LmuLiveSource()


class Aufnahme:
    """Der LMU-Recorder als Knopf im Prototyp: läuft in einem eigenen Hintergrund-Faden.

    Schreibt in denselben Ordner wie der eigenständige Recorder (``Boxenfunk-Aufnahmen`` neben
    der exe), im selben Format. Liest den Spielspeicher getrennt von den Overlays.
    """

    def __init__(self, factory=None, folder: Path | None = None) -> None:
        from boxenfunk.recorder.recorder import default_folder

        self.folder = folder or default_folder()
        self._factory = factory or self._default_factory
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._rec = None
        self.last_log = ""

    def _default_factory(self, folder: Path, log):
        from boxenfunk.adapters.lmu.shm import LmuSharedMemory
        from boxenfunk.recorder.recorder import Recorder

        return Recorder(LmuSharedMemory(), folder, log=log)

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _log(self, msg: str) -> None:
        self.last_log = msg

    def start(self) -> tuple[bool, str]:
        if self.running:
            return True, "Aufnahme läuft schon"
        try:
            self._rec = self._factory(self.folder, self._log)
        except Exception as e:
            return False, f"Aufnahme konnte nicht starten: {e}"
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._rec.run, kwargs={"stop": self._stop}, daemon=True
        )
        self._thread.start()
        return True, f"Aufnahme läuft · Ordner: {self.folder}"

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
