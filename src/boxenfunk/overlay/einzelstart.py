"""Boxenfunk läuft nur einmal: Ein zweiter Start holt das Fenster des ersten nach vorn.

Zwei gleichzeitig laufende Boxenfunk (z. B. Autostart und danach ein Doppelklick) zeigen jedes
Overlay doppelt, und F10 wirkt nur auf eins davon. Der erste Start öffnet deshalb einen lokalen
Briefkasten (``QLocalServer``, nur für denselben Windows-Nutzer). Antwortet dort schon jemand,
beendet sich der zweite Start wieder. Antwortet niemand, startet Boxenfunk ganz normal.
"""

from __future__ import annotations

import contextlib
import getpass
import hashlib
import sys

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

SHOW = b"zeigen"  # Doppelklick: Fenster nach vorn holen
QUIET = b"still"  # Autostart: nur prüfen, ob schon eins läuft
ANSWER = b"ok"
# Verbunden heißt schon: da läuft eins. Es kann nur gerade beschäftigt sein (z. B. beim Start),
# deshalb lange auf die Antwort warten. Erst danach gilt es als abgestürzt.
WAIT_MS = 10_000


def server_name() -> str:
    try:
        user = getpass.getuser()
    except Exception:
        user = ""
    return "Boxenfunk-" + hashlib.sha256(user.encode("utf-8")).hexdigest()[:12]


class SingleInstance(QObject):
    show_requested = Signal()

    def __init__(self, name: str | None = None) -> None:
        super().__init__()
        self.name = name or server_name()
        self._server: QLocalServer | None = None

    def other_is_running(self, show: bool = True) -> bool:
        """Läuft schon ein Boxenfunk und antwortet es? Holt mit ``show`` dessen Fenster vor."""
        s = QLocalSocket()
        s.connectToServer(self.name)
        if not s.waitForConnected(500):
            return False
        if show and sys.platform == "win32":
            # Windows lässt sonst kein fremdes Fenster nach vorn
            import ctypes

            with contextlib.suppress(Exception):
                ctypes.windll.user32.AllowSetForegroundWindow(-1)
        s.write(SHOW if show else QUIET)
        s.waitForBytesWritten(WAIT_MS)
        # Die Antwort kann schon beim Schreiben eingetroffen sein, dann käme kein Signal mehr
        ok = (s.bytesAvailable() > 0 or s.waitForReadyRead(WAIT_MS)) and s.readAll() == ANSWER
        s.disconnectFromServer()
        return ok

    def listen(self) -> bool:
        srv = QLocalServer(self)
        srv.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        if not srv.listen(self.name):
            QLocalServer.removeServer(self.name)  # Rest eines Absturzes (nur Linux/macOS)
            if not srv.listen(self.name):
                return False
        srv.newConnection.connect(self._on_connection)
        self._server = srv
        return True

    def _on_connection(self) -> None:
        s = self._server.nextPendingConnection()
        if s is None:
            return
        s.disconnected.connect(s.deleteLater)
        s.readyRead.connect(lambda: self._on_message(s))
        if s.bytesAvailable():
            self._on_message(s)

    def _on_message(self, s: QLocalSocket) -> None:
        msg = bytes(s.readAll())
        if not msg:
            return
        s.write(ANSWER)
        s.flush()
        if msg == SHOW:
            self.show_requested.emit()

    def close(self) -> None:
        if self._server is not None:
            self._server.close()
            self._server = None
