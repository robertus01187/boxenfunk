"""Gemeinsame Test-Regeln.

Fehler in Widgets und in der Datenschleife fängt Boxenfunk im Betrieb ab und schreibt sie ins
Protokoll. In Tests sollen sie weiter auffallen: Steht am Ende ein Fehler im Protokoll, schlägt
der Test fehl. Ausnahme: Tests, die einen Fehler absichtlich auslösen (``@pytest.mark.mit_fehler``).
"""

from __future__ import annotations

import logging

import pytest


@pytest.fixture(autouse=True)
def _keine_verschluckten_fehler(request, caplog):
    yield
    if request.node.get_closest_marker("mit_fehler"):
        return
    errors = [
        r.getMessage() + (f": {r.exc_info[1]!r}" if r.exc_info else "")
        for r in caplog.get_records("call")
        if r.name.startswith("boxenfunk") and r.levelno >= logging.ERROR
    ]
    assert not errors, "Fehler im Protokoll: " + "; ".join(errors)
