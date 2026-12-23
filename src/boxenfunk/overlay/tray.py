"""Symbol neben der Uhr (W-41): Boxenfunk läuft beim Autostart unsichtbar mit.

Linksklick öffnet das Startfenster, Rechtsklick zeigt ein kleines Menü. Das Symbol wird
gezeichnet (kein Bild im Paket) und dient auch als Fenstersymbol.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QRectF, Qt
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

if TYPE_CHECKING:
    from boxenfunk.overlay.controller import Controller


def app_icon() -> QIcon:
    """Dunkles Quadrat mit gelbem „B“ (Farben des Logos im Startfenster)."""
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#16181c"))
        p.drawRoundedRect(QRectF(0, 0, size, size), size * 0.2, size * 0.2)
        p.setBrush(QColor("#ffb21e"))
        p.drawRect(QRectF(size * 0.16, size * 0.82, size * 0.68, max(1.0, size * 0.07)))
        f = QFont("Segoe UI")
        f.setPixelSize(max(8, int(size * 0.7)))
        f.setWeight(QFont.Weight.Black)
        p.setFont(f)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(0, -size * 0.06, size, size * 0.94), Qt.AlignmentFlag.AlignCenter, "B")
        p.end()
        icon.addPixmap(pm)
    return icon


class Tray(QObject):
    def __init__(self, ctl: Controller) -> None:
        super().__init__(ctl)
        self.ctl = ctl
        self.menu = QMenu()
        self.open_action = QAction("Boxenfunk öffnen", self.menu)
        self.open_action.triggered.connect(ctl.bring_to_front)
        self.hide_action = QAction("Overlays ausblenden (F10)", self.menu)
        self.hide_action.setCheckable(True)
        self.hide_action.triggered.connect(lambda _on=False: ctl._on_hotkey("overlays"))
        self.move_action = QAction("Overlay verschieben (Strg+F10)", self.menu)
        self.move_action.setCheckable(True)
        self.move_action.triggered.connect(lambda _on=False: ctl._on_hotkey("verschieben"))
        self.quit_action = QAction("Boxenfunk beenden", self.menu)
        self.quit_action.triggered.connect(QApplication.quit)
        self.menu.addAction(self.open_action)
        self.menu.addSeparator()
        self.menu.addAction(self.hide_action)
        self.menu.addAction(self.move_action)
        self.menu.addSeparator()
        self.menu.addAction(self.quit_action)
        self.menu.aboutToShow.connect(self.refresh)
        self.icon = QSystemTrayIcon(app_icon(), self)
        self.icon.setToolTip("Boxenfunk")
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._activated)

    @staticmethod
    def available() -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable()

    def show(self) -> None:
        self.icon.show()

    def hide(self) -> None:
        self.icon.hide()

    def refresh(self) -> None:
        self.hide_action.setChecked(self.ctl.overlays_hidden)
        self.move_action.setChecked(self.ctl.move_btn.isChecked())

    def _activated(self, reason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.ctl.bring_to_front()
