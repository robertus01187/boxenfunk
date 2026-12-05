"""Kleine Abfrage der REST-Schnittstelle von Le Mans Ultimate (nur lesend).

LMU beantwortet auf ``http://localhost:6397`` Fragen zum Spiel. TinyPedal (GPLv3,
``adapter/lmu_restapi.py``) liest dort u. a. ``/rest/strategy/pitstop-estimate``: die Standzeit,
die das Spiel für das gerade eingestellte Boxenmenü schätzt (``total``, Sekunden). Boxenfunk
fragt das einmal pro Sekunde im Hintergrund ab, damit das Overlay nie darauf wartet.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.request

URL = "http://localhost:6397/rest/strategy/pitstop-estimate"
INTERVAL = 1.0  # s zwischen zwei Abfragen
TIMEOUT = 0.5
FRESH = 5.0  # s: ältere Antworten gelten nicht mehr


def parse_estimate(raw: bytes) -> float | None:
    try:
        v = json.loads(raw.decode("utf-8")).get("total")
    except (ValueError, AttributeError, UnicodeDecodeError):
        return None
    return float(v) if isinstance(v, int | float) and v > 0 else None


class PitEstimate:
    """Hintergrund-Abfrage der Standzeit aus dem Boxenmenü."""

    def __init__(self, url: str = URL) -> None:
        self.url = url
        self._value: float | None = None
        self._at = 0.0
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        # Ohne Proxy: localhost direkt fragen
        self._open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="lmu-rest", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    @property
    def value(self) -> float | None:
        return self._value if time.monotonic() - self._at < FRESH else None

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                with self._open(self.url, timeout=TIMEOUT) as r:
                    v = parse_estimate(r.read())
                if v is not None:
                    self._value, self._at = v, time.monotonic()
            except Exception:  # Spiel zu, Schnittstelle aus: einfach später nochmal
                pass
            self._stop.wait(INTERVAL)
