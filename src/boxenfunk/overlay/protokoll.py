"""Fehlerprotokoll: schreibt Fehler in ``boxenfunk.log`` neben den Einstellungen.

Die exe hat kein Konsolenfenster, ohne Datei gingen alle Meldungen verloren. Die Datei bleibt
klein (höchstens zwei Dateien mit je 500 KB) und enthält nur Meldungen des Programms.
"""

from __future__ import annotations

import logging
import platform
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from boxenfunk import __version__

LOG_NAME = "boxenfunk.log"
MAX_BYTES = 500_000

log = logging.getLogger("boxenfunk")


def setup(folder: Path) -> Path | None:
    """Protokoll einschalten. Gibt die Datei zurück, None wenn der Ordner nicht beschreibbar ist."""
    path = folder / LOG_NAME
    try:
        folder.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=1, encoding="utf-8")
    except OSError:
        return None
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.info("Start Boxenfunk %s, %s", __version__, platform.platform())

    def unhandled(kind, value, tb) -> None:
        log.critical("Unerwarteter Fehler", exc_info=(kind, value, tb))
        if sys.stderr is not None:
            sys.__excepthook__(kind, value, tb)

    def in_thread(args) -> None:
        if args.exc_type is not SystemExit:
            unhandled(args.exc_type, args.exc_value, args.exc_traceback)

    sys.excepthook = unhandled
    threading.excepthook = in_thread
    return path
