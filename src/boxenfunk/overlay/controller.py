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
    QMessageBox,
    QWidget,
)

from boxenfunk import __version__, updater
from boxenfunk.core.teamcar import TeamCar, car_label
from boxenfunk.core.tracker import SessionTracker
from boxenfunk.overlay import options, startfenster, system
from boxenfunk.overlay.anim import DEFAULT as ANIM_DEFAULT
from boxenfunk.overlay.base import Overlay
from boxenfunk.overlay.style import apply_style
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
        # Einstellungen je Widget („Bearbeiten“), mit Übernahme der früheren Einzelwerte
        self._load_widget_opts()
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
        self.enabled = {o.key: self.cfg.get("an", {}).get(o.key, True) for o in self.overlays}
        self._demo = None  # Beispielrennen für die Vorschau, erst beim ersten Öffnen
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
            if o.key in saved:
                x, y = saved[o.key]
            elif geo is not None:
                fx, fy = DEFAULT_POS.get(o.key, (0.1, 0.1))
                x, y = geo.x() + int(geo.width() * fx), geo.y() + int(geo.height() * fy)
            else:
                x, y = 100, 100
            o.move(int(x), int(y))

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
        presets = self.cfg.get("presets", {})
        for (key, sit), b in self.sit_buttons.items():
            on = self.enabled[key] if sit == self.preset else presets.get(sit, {}).get("an", {})
            b.blockSignals(True)
            b.setChecked(bool(on if isinstance(on, bool) else on.get(key, True)))
            b.blockSignals(False)
        for key, th in self.thumbs.items():
            th.dim = not self.enabled[key]
            th.update()
        label = dict(PRESETS)[self.preset]
        mode = "automatisch" if self.preset_mode == "auto" else "festgehalten zum Bearbeiten"
        self.preset_label.setText(f"Voreinstellung: {label} ({mode})")
        n_on = sum(1 for v in self.enabled.values() if v)
        self.widgets_ctx.setText(
            f"LMU · Voreinstellung „{label}“ ({mode}) · {n_on} von {len(self.overlays)} an"
        )
        for key, (pill, count, btn) in self.preset_rows.items():
            an = self.enabled if key == self.preset else presets.get(key, {}).get("an", {})
            k = sum(1 for o in self.overlays if an.get(o.key, True))
            count.setText(f"{k} von {len(self.overlays)} Widgets an")
            pill.setVisible(key == self.preset)
            pill.setObjectName("pill" if self.preset_mode == "auto" else "pilledit")
            pill.setText("aktiv" if self.preset_mode == "auto" else "wird bearbeitet")
            pill.style().unpolish(pill)
            pill.style().polish(pill)
            btn.setEnabled(self.preset_mode != key)

    def _set_sit(self, key: str, sit: str, on: bool) -> None:
        """Buchstabe auf einer Widget-Kachel: Widget in dieser Situation zeigen oder nicht."""
        if sit == self.preset:
            self.checks[key].setChecked(on)  # löst _toggle aus
            return
        pr = self.cfg.setdefault("presets", {}).setdefault(sit, self._current_layout())
        pr.setdefault("an", {})[key] = on
        save_config(self.cfg_path, self.cfg)
        self._refresh_start()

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

    def _load_widget_opts(self) -> None:
        saved = self.cfg.get("widget_einstellungen", {})
        for o in self.overlays:
            mine = dict(saved.get(o.key, {}))
            # Werte aus Boxenfunk 0.6–0.8 übernehmen, solange es noch keine neuen gibt
            if o.key == "standings":
                if "klassen" not in mine and self.cfg.get("standings_klassen") == "meine":
                    mine["klassen"] = "meine"
                if "namen" not in mine and self.cfg.get("standings_namen") == "ausblenden":
                    mine["namen"] = "ausblenden"
            if o.key == "energie":
                if "sicherheit" not in mine and "energie_sicherheitsrunden" in self.cfg:
                    mine["sicherheit"] = self.cfg["energie_sicherheitsrunden"]
                if "bausteine" not in mine and self.cfg.get("energie_nachtanken") is False:
                    d = options.defaults(o.OPTIONS)["bausteine"]
                    mine["bausteine"] = [k for k in d if k != "refuel"]
            o.set_opts(options.load(o.OPTIONS, mine))

    def set_widget_opt(self, key: str, name: str, value) -> None:
        """Eine Einstellung eines Widgets ändern (aus dem Einstellfenster), sofort wirksam."""
        o = self._overlay(key)
        vals = dict(o.opts)
        vals[name] = value
        o.set_opts(vals)
        self._store_widget_opts(o)
        d = getattr(self, "widget_dialogs", {}).get(key)
        if d is not None:
            d[0].preview.set_opts(o.opts)
            d[0].pane.refresh()

    def reset_widget_opts(self, key: str) -> None:
        o = self._overlay(key)
        o.set_opts(options.defaults(o.OPTIONS))
        self._store_widget_opts(o)
        d = getattr(self, "widget_dialogs", {}).get(key)
        if d is not None:
            d[0].refresh_controls()
            d[0].preview.set_opts(o.opts)
            d[0].pane.refresh()

    def _store_widget_opts(self, o: Overlay) -> None:
        self.cfg.setdefault("widget_einstellungen", {})[o.key] = options.changed_only(
            o.OPTIONS, o.opts
        )
        self._save()

    def demo(self):
        """Beispielrennen für die Vorschau (overlay/demo.py), einmal angelegt."""
        if self._demo is None:
            from boxenfunk.overlay.demo import DemoRace

            self._demo = DemoRace()
        return self._demo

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

    def _toggle(self, key: str, on: bool) -> None:
        self.enabled[key] = on
        self._save()
        self._refresh_visibility()
        self._refresh_start()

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
        self._refresh_start()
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
                o.on_data()
                o.update()

    def show(self) -> None:
        self.window.show()
        self._refresh_visibility()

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
