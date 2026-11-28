"""Windows-Anbindung für das Startfenster: Tasten im Spiel (F10, Strg+F10) und Autostart.

Beides gibt es nur unter Windows. Auf anderen Systemen (Tests unter Linux) tun die Funktionen
nichts und melden das zurück.

Tasten: Windows ``RegisterHotKey`` in einem eigenen Faden mit eigener Nachrichtenschleife. So
kommen die Tasten auch an, wenn LMU im Vordergrund ist. Wie TinyPedal (``hotkey_control.py``,
dort über die Bibliothek ``pynput``) wirken die Tasten global; Boxenfunk braucht dafür keine
zusätzliche Bibliothek.

Autostart: Eintrag „Boxenfunk“ unter ``HKCU\\...\\CurrentVersion\\Run`` (ohne Adminrechte, W-41).
"""

from __future__ import annotations

import contextlib
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Signal

IS_WIN = sys.platform == "win32"

# Tasten wie im Startfenster-Entwurf
HOTKEYS = {
    "overlays": ("F10", 0x0000, 0x79),  # (Anzeige, Zusatztaste, Taste)
    "verschieben": ("Strg+F10", 0x0002, 0x79),  # MOD_CONTROL
}
_MOD_NOREPEAT = 0x4000
_WM_HOTKEY = 0x0312
_WM_QUIT = 0x0012


class Hotkeys(QObject):
    """Meldet gedrückte Tasten als Signal (im Qt-Hauptfaden zugestellt)."""

    pressed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._thread: threading.Thread | None = None
        self._thread_id = 0
        self.registered: list[str] = []
        self.failed: list[str] = []

    def start(self) -> None:
        if not IS_WIN or self._thread is not None:
            return
        ready = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(ready,), daemon=True)
        self._thread.start()
        ready.wait(2.0)

    def _run(self, ready: threading.Event) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self._thread_id = kernel32.GetCurrentThreadId()
        names = list(HOTKEYS)
        for i, name in enumerate(names, start=1):
            _label, mod, vk = HOTKEYS[name]
            if user32.RegisterHotKey(None, i, mod | _MOD_NOREPEAT, vk):
                self.registered.append(name)
            else:  # Taste schon von einem anderen Programm belegt
                self.failed.append(name)
        ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == _WM_HOTKEY and 1 <= msg.wParam <= len(names):
                self.pressed.emit(names[msg.wParam - 1])
        for i in range(1, len(names) + 1):
            user32.UnregisterHotKey(None, i)

    def stop(self) -> None:
        if not IS_WIN or self._thread is None or not self._thread_id:
            return
        import ctypes

        ctypes.windll.user32.PostThreadMessageW(self._thread_id, _WM_QUIT, 0, 0)
        self._thread.join(1.0)
        self._thread = None


# -- Autostart --

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_RUN_NAME = "Boxenfunk"


def autostart_possible() -> bool:
    """Nur die fertige exe unter Windows kann sich in den Autostart eintragen."""
    return IS_WIN and bool(getattr(sys, "frozen", False))


def autostart_command() -> str:
    exe = Path(sys.executable).resolve()
    return f'"{exe}" --hintergrund'


def autostart_enabled() -> bool:
    if not IS_WIN:
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as k:
            winreg.QueryValueEx(k, _RUN_NAME)
            return True
    except OSError:
        return False


def set_autostart(on: bool) -> bool:
    """Autostart an/aus. Gibt zurück, ob es geklappt hat."""
    if not autostart_possible():
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, _RUN_NAME, 0, winreg.REG_SZ, autostart_command())
            else:
                with contextlib.suppress(FileNotFoundError):
                    winreg.DeleteValue(k, _RUN_NAME)
        return True
    except OSError:
        return False
