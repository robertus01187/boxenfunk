"""Knopf „Renningenieur“ im Startfenster: Rennen auswählen, auswerten, Seite im Browser öffnen.

- Laufendes Rennen: die Daten sammelt der Controller nebenbei, die Seite zeigt den Stand von eben.
- Aufnahme: wird in einem eigenen Prozess gelesen (acht Stunden dauern etwa eine Minute), damit
  die Overlays dabei flüssig bleiben.
"""

from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from boxenfunk.engineer import bericht, lesen

if TYPE_CHECKING:
    from boxenfunk.overlay.controller import Controller

log = logging.getLogger(__name__)

DIALOG_STYLE = """
QListWidget { background:#121417; border:1px solid #3a3f48; border-radius:4px; font-size:14px; }
QListWidget::item { padding:8px 10px; }
QListWidget::item:selected { background:#4a6fb3; color:#ffffff; }
QProgressBar { background:#121417; border:1px solid #3a3f48; border-radius:4px; height:18px;
  text-align:center; }
QProgressBar::chunk { background:#4a6fb3; border-radius:3px; }
"""


def command(files: list[Path], target: Path, team: dict) -> list[str]:
    """Aufruf, mit dem Boxenfunk sich selbst zum Auswerten startet."""
    cmd = [sys.executable]
    if not getattr(sys, "frozen", False):
        cmd += ["-m", "boxenfunk.app"]
    cmd += [f"--ausgabe={target}"]
    if team.get("id"):
        cmd += [f"--teamauto={team['id']}", f"--teamname={team.get('team', '')}"]
    return [*cmd, "--auswerten", *map(str, files)]


class EngineerDialog(QDialog):
    def __init__(self, ctl: Controller, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctl = ctl
        self.setWindowTitle("Renningenieur")
        self.setStyleSheet(DIALOG_STYLE)
        self.resize(560, 420)
        self.proc: subprocess.Popen | None = None
        self.target: Path | None = None
        self.open_url = QDesktopServices.openUrl  # in Tests ersetzbar
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        info = QLabel(
            "Zeigt ein Rennen als Seite im Browser: Stints und Fahrer, Rundenzeiten, Verbrauch, "
            "Boxenstopps, Platz im Rennverlauf und Varianten für den Rest. Welches Rennen?"
        )
        info.setWordWrap(True)
        lay.addWidget(info)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _i: self.start())
        self.list.currentRowChanged.connect(lambda _r: self._refresh_buttons())
        lay.addWidget(self.list, 1)
        self.message = QLabel("")
        self.message.setObjectName("hint")
        self.message.setWordWrap(True)
        lay.addWidget(self.message)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.hide()
        lay.addWidget(self.bar)
        row = QHBoxLayout()
        other = QPushButton("Andere Aufnahme …")
        other.setToolTip("Aufnahme aus einem anderen Ordner, z. B. von einem Teamkollegen")
        other.clicked.connect(self._pick)
        row.addWidget(other)
        row.addStretch(1)
        self.go = QPushButton("Seite öffnen")
        self.go.setObjectName("pri")
        self.go.setDefault(True)
        self.go.clicked.connect(self.start)
        row.addWidget(self.go)
        lay.addLayout(row)
        self.timer = QTimer(self)
        self.timer.setInterval(300)
        self.timer.timeout.connect(self._poll)

    # -- Liste --

    def refresh(self) -> None:
        self.list.clear()
        race = self.ctl.engineer.race
        if self.ctl.state is not None and race is not None and race.laps:
            it = QListWidgetItem(f"● Laufendes Rennen · {race.track} · Runde {race.laps[-1].no}")
            it.setData(256, "live")
            self.list.addItem(it)
        for rec in lesen.find(self.ctl.recording_folders()):
            self._add(rec)
        if self.list.count():
            self.list.setCurrentRow(0)
        elif self.proc is None:
            self.message.setText(
                "Noch keine Aufnahme gefunden. Starte vor dem nächsten Rennen unter "
                "„Einstellungen“ die Aufnahme, oder wähle eine Datei aus einem anderen Ordner."
            )
        self._refresh_buttons()

    def _add(self, rec: lesen.Recording, first: bool = False) -> None:
        it = QListWidgetItem(rec.label)
        it.setData(256, rec)
        it.setToolTip(str(rec.files[0].parent))
        self.list.insertItem(0 if first else self.list.count(), it)

    def _pick(self) -> None:
        names, _ = QFileDialog.getOpenFileNames(
            self, "Aufnahme wählen", "", "Boxenfunk-Aufnahmen (*.jsonl.gz)"
        )
        if names:
            self.add_folder({Path(n).parent for n in names}, {Path(n) for n in names})

    def add_folder(self, folders: set[Path], chosen: set[Path]) -> None:
        """Gewählte Dateien mit allen Teilen derselben Aufnahme in die Liste nehmen."""
        found = [r for r in lesen.find(sorted(folders)) if chosen & set(r.files)]
        if not found:
            self.message.setText("Das ist keine Boxenfunk-Aufnahme (Name wie „LMU_…_teil01“).")
            return
        for rec in found:
            self._add(rec, first=True)
        self.list.setCurrentRow(0)

    def _refresh_buttons(self) -> None:
        self.go.setEnabled(self.proc is None and self.list.currentItem() is not None)

    # -- Auswerten --

    def start(self) -> None:
        it = self.list.currentItem()
        if it is None or self.proc is not None:
            return
        rec = it.data(256)
        try:
            if rec == "live":
                self._open_live()
            else:
                self._start_process(rec)
        except Exception as e:
            log.exception("Renningenieur-Seite konnte nicht erstellt werden")
            self.message.setText(f"Hat nicht geklappt: {e}")

    def _open_live(self) -> None:
        race = self.ctl.engineer.race
        if race is None or len(race.laps) < 2:
            self.message.setText("Dafür braucht es mindestens zwei gefahrene Runden im Rennen.")
            return
        target = self.ctl.cfg_path.with_name("Renningenieur_aktuell.html")
        self._show(bericht.write(bericht.build(race, live=True), target))

    def _start_process(self, rec: lesen.Recording) -> None:
        self.target = rec.files[0].with_name(rec.report_name)
        flags = 0
        if sys.platform == "win32":  # ohne Konsolenfenster, mit niedriger Priorität
            flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
        self._status_path().unlink(missing_ok=True)
        self.proc = subprocess.Popen(  # noqa: S603
            command(rec.files, self.target, self.ctl.teamcar.to_cfg()),
            creationflags=flags,
            stdin=subprocess.DEVNULL,
        )
        self.message.setText("Aufnahme wird gelesen …")
        self.bar.setValue(0)
        self.bar.show()
        self.timer.start()
        self._refresh_buttons()

    def _status_path(self) -> Path:
        return self.target.with_name(self.target.name + ".status")

    def _poll(self) -> None:
        code = self.proc.poll() if self.proc is not None else 0
        try:
            status = self._status_path().read_text(encoding="utf-8")
        except OSError:
            status = ""
        if status.isdigit():
            self.bar.setValue(int(status))
        if code is None:
            return
        self.timer.stop()
        self.proc = None
        self.bar.hide()
        self._status_path().unlink(missing_ok=True)
        if status == "fertig":
            self._show(self.target)
        else:
            log.warning("Auswertung beendet mit %s: %s", code, status)
            why = status.removeprefix("Fehler: ") if status.startswith("Fehler") else ""
            self.message.setText(why or "Die Auswertung wurde unerwartet beendet.")
        self._refresh_buttons()

    def _show(self, path: Path) -> None:
        self.message.setText(f"Fertig. Gespeichert unter: {path}")
        self.open_url(QUrl.fromLocalFile(str(path)))

    def stop(self) -> None:
        """Programm wird beendet: laufende Auswertung nicht zurücklassen."""
        self.timer.stop()
        if self.proc is not None:
            self.proc.kill()
            self.proc.wait(5)
            self.proc = None
            self._status_path().unlink(missing_ok=True)
