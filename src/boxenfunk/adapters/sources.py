"""Datenquellen, die ``RaceState`` liefern: live aus LMU oder iRacing oder aus einer Aufnahme.

Alle haben dieselbe Schnittstelle ``poll() -> RaceState | None`` und einen Text ``status``.
``AutoLiveSource`` fragt beide Spiele ab und nimmt das, das gerade läuft (wie TinyPedal je Spiel
einen eigenen Leser hat, dahinter aber dieselben Widgets).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from pathlib import Path

from boxenfunk.adapters.lmu.translate import speed_kmh, to_race_state
from boxenfunk.model.race_state import PlayerState, RaceState

log = logging.getLogger(__name__)

STALE_AFTER = 10.0  # s ohne laufende Spielzeit: als „Spiel läuft nicht“ werten


class LmuLiveSource:
    """Liest den Shared Memory von Le Mans Ultimate (nur lesend)."""

    def __init__(self, name: str | None = None) -> None:
        from boxenfunk.adapters.lmu.shm import LmuSharedMemory

        self._shm = LmuSharedMemory(name) if name else LmuSharedMemory()
        self._last_et: float | None = None
        self._last_change = 0.0
        self._seen_running = False  # Spielzeit lief seit dem Start von Boxenfunk mindestens einmal
        self.status = "Warte auf Le Mans Ultimate …"
        from boxenfunk.adapters.lmu.rest import PitEstimate

        self._rest = PitEstimate()

    def poll_inputs(self, pl: PlayerState) -> bool:
        """Schneller Weg nur fürs eigene Auto (Pedale, Gang, Tempo, Delta), direkt aus dem Speicher.

        Liest wenige Werte ohne die ganze Datenkopie, damit Input-Graph und Delta flüssig laufen.
        """
        tel = self._shm._live.telemetry
        idx = tel.playerVehicleIdx
        if not tel.playerHasVehicle or not 0 <= idx < len(tel.telemInfo):
            return False
        t = tel.telemInfo[idx]
        et = float(t.mElapsedTime)
        if pl.input_time is not None and et == pl.input_time:
            return False
        pl.input_time = et
        pl.throttle = float(t.mFilteredThrottle)
        pl.brake = float(t.mFilteredBrake)
        pl.steering = float(t.mFilteredSteering)
        pl.clutch = float(t.mFilteredClutch)
        pl.gear = int(t.mGear)
        v = t.mLocalVel
        pl.speed_kmh = speed_kmh({"x": v.x, "y": v.y, "z": v.z})
        pl.rpm = float(t.mEngineRPM)
        pl.limiter = bool(t.mSpeedLimiter)
        pl.abs_active = bool(t.mABSActive)
        pl.tc_active = bool(t.mTCActive)
        pl.delta_best = float(t.mDeltaBest)
        pl.wheel_rot = [float(w.mRotation) for w in t.mWheels]
        return True

    def poll(self) -> RaceState | None:
        from boxenfunk.recorder.snapshot import snapshot

        self._shm.update()
        data = self._shm.data
        si = data.scoring.scoringInfo
        # Ohne eigenes Auto (playerHasVehicle 0) weiterlesen: dann schaust du zu (Teamauto)
        if si.mNumVehicles <= 0:
            self.status = "Warte auf Le Mans Ultimate … (keine Session)"
            return None
        et = si.mCurrentET
        now = time.time()
        if self._last_et is None:
            self._last_et = et  # erster Wert: kann ein alter Rest sein, wenn LMU nicht läuft
        elif et != self._last_et:
            self._last_et = et
            self._last_change = now
            self._seen_running = True
        # Overlays erst zeigen, wenn die Spielzeit wirklich läuft. Steht sie länger still (Spiel
        # zu, Pause, Menü), verschwinden die Overlays wieder.
        if not self._seen_running or now - self._last_change > STALE_AFTER:
            self.status = (
                "LMU verbunden, Spiel pausiert oder im Menü"
                if self._seen_running
                else "Warte auf Le Mans Ultimate …"
            )
            return None
        snap = snapshot(data)
        snap["t"] = now
        # Lenkung/Kupplung lässt der Recorder weg; live wollen wir sie fürs Input-Widget.
        idx = data.telemetry.playerVehicleIdx
        if 0 <= idx < len(data.telemetry.telemInfo):
            t = data.telemetry.telemInfo[idx]
            for c in snap["c"].values():
                if c["s"].get("mIsPlayer") and "v" in c:
                    c["v"]["mFilteredSteering"] = float(t.mFilteredSteering)
                    c["v"]["mFilteredClutch"] = float(t.mFilteredClutch)
        st = to_race_state(snap)
        # Standzeit aus dem Boxenmenü (für den Circle of Doom), im Hintergrund abgefragt
        self._rest.start()
        if st.player is not None:
            st.player.pit_menu_time = self._rest.value
        self.status = f"LMU verbunden · {st.track}"
        return st


class IRacingLiveSource:
    """Liest die Live-Daten von iRacing (iRacing SDK über ``pyirsdk``, nur lesend)."""

    def __init__(self, src=None) -> None:
        from boxenfunk.adapters.iracing.sdk import IRacingSource, make_overlay_irsdk
        from boxenfunk.adapters.iracing.translate import IRacingTranslator

        self._src = src if src is not None else IRacingSource(make_overlay_irsdk())
        self._tr = IRacingTranslator()
        self._last_tick: int | None = None
        self._last_change = 0.0
        self._seen_running = False
        self.connected = False
        self.status = "Warte auf iRacing …"

    def poll_inputs(self, pl: PlayerState) -> bool:
        """Schneller Weg fürs eigene Auto (Pedale, Lenkung, Gang): iRacing liefert 60-mal pro
        Sekunde."""
        from boxenfunk.adapters.iracing.translate import read_inputs

        ir = self._src.ir
        try:
            if not self.connected or not ir.is_connected or not ir["IsOnTrack"]:
                return False
            ir.freeze_var_buffer_latest()
            t = float(ir["SessionTime"])
            if pl.input_time is not None and t == pl.input_time:
                return False
            pl.input_time = t
            read_inputs(ir, pl)
            return True
        except Exception:
            return False

    def poll(self) -> RaceState | None:
        from boxenfunk.recorder.iracing_snapshot import snapshot

        if not self._src.update():
            self.connected = False
            self._seen_running = False
            self._last_tick = None
            self.status = "Warte auf iRacing …"
            return None
        self.connected = True
        tick = self._src.get("SessionTime")
        now = time.time()
        if self._last_tick is None:
            self._last_tick = tick
        elif tick != self._last_tick:
            self._last_tick = tick
            self._last_change = now
            self._seen_running = True
        if not self._seen_running or now - self._last_change > STALE_AFTER:
            self.status = (
                "iRacing verbunden, Spiel pausiert oder im Menü"
                if self._seen_running
                else "Warte auf iRacing …"
            )
            return None
        snap = snapshot(self._src)
        if not snap["c"]:
            self.status = "Warte auf iRacing … (keine Session)"
            return None
        snap["t"] = now
        st = self._tr.translate(snap, self._src.session_info())
        if st.player is not None:
            from boxenfunk.adapters.iracing.translate import read_inputs

            # Lenkung lässt der Recorder weg, live wollen wir sie fürs Input-Widget
            read_inputs(_IrGetter(self._src), st.player)
        self.status = f"iRacing verbunden · {st.track}"
        return st

    def close(self) -> None:
        self._src.close()


class _IrGetter:
    def __init__(self, src) -> None:
        self._src = src

    def __getitem__(self, name: str):
        return self._src.get(name)


class AutoLiveSource:
    """Fragt LMU und iRacing ab und liefert die Daten des Spiels, das gerade läuft.

    ``sim`` sagt, welches Spiel zuletzt Daten geliefert hat ("LMU", "iRacing" oder None);
    der ``RaceState`` selbst trägt es ebenfalls (``RaceState.sim``).
    """

    def __init__(self, lmu=None, iracing=None) -> None:
        self._lmu = lmu
        self._ir = iracing
        if self._lmu is None:
            try:
                self._lmu = LmuLiveSource()
            except Exception:  # z. B. nicht unter Windows
                self._lmu = None
        if self._ir is None:
            try:
                self._ir = IRacingLiveSource()
            except Exception:
                self._ir = None
        self.sim: str | None = None
        self._errors: dict[str, str] = {}  # letzter gemeldeter Fehler je Spiel
        self.status = "Warte auf LMU oder iRacing …"

    def _sources(self):
        # Das Spiel, das zuletzt lief, zuerst fragen
        both = [("LMU", self._lmu), ("iRacing", self._ir)]
        if self.sim == "iRacing":
            both.reverse()
        return [(n, s) for n, s in both if s is not None]

    def poll_inputs(self, pl: PlayerState) -> bool:
        for name, src in self._sources():
            if name == self.sim:
                return src.poll_inputs(pl)
        return False

    def poll(self) -> RaceState | None:
        waiting = []
        for name, src in self._sources():
            try:
                st = src.poll()
                self._errors.pop(name, None)
            except Exception as e:
                st = None
                # Nicht still verschlucken: einmal je Fehler ins Protokoll und in den Status
                msg = f"{type(e).__name__}: {e}"
                if self._errors.get(name) != msg:
                    self._errors[name] = msg
                    log.exception("Fehler beim Lesen von %s", name)
                waiting.append(f"Fehler beim Lesen von {name} ({msg})")
                continue
            if st is not None:
                self.sim = name
                self.status = src.status
                return st
            if "verbunden" in src.status:
                waiting.append(src.status)
        self.status = waiting[0] if waiting else "Warte auf LMU oder iRacing …"
        return None


class ReplaySource:
    """Spielt eine Aufnahme (Datei oder Ordner mit ``*.jsonl.gz``) in Echtzeit × ``speed`` ab."""

    def __init__(self, path: Path, speed: float = 1.0, skip_to_race: bool = False) -> None:
        self.path = Path(path)
        self.speed = speed
        self._frames = self._iter()
        self._next: RaceState | None = None
        self._rec_t0: float | None = None
        self._wall_t0: float | None = None
        self._state: RaceState | None = None
        self.finished = False
        self.status = f"Wiedergabe: {self.path.name}"
        if skip_to_race:
            self._skip_to_race()

    def _iter(self) -> Iterator[RaceState]:
        from boxenfunk.adapters.iracing.translate import IRacingTranslator
        from boxenfunk.recorder.delta import DeltaDecoder
        from boxenfunk.recorder.files import read_lines, recording_files

        dec = DeltaDecoder()
        iracing: IRacingTranslator | None = None
        for f in recording_files(self.path):
            for line in read_lines(f):
                if line.get("typ"):
                    if line.get("sim") == "iRacing":
                        iracing = iracing or IRacingTranslator()
                    continue
                si = line.pop("si", None)
                st = dec.apply(line)
                if iracing is not None:
                    iracing.set_session_info(si)
                # Der Decoder ändert sein Dict laufend, deshalb sofort übersetzen.
                if st is not None and st["c"]:
                    if iracing is not None:
                        yield iracing.translate(st)
                    else:
                        yield to_race_state(st)

    def _skip_to_race(self) -> None:
        from boxenfunk.model.race_state import Phase, SessionKind

        for st in self._frames:
            if st.session_kind == SessionKind.RENNEN and st.phase != Phase.GARAGE:
                self._state = st
                return

    def frames(self) -> Iterator[RaceState]:
        """Alle Messpunkte so schnell wie möglich (für Tests und Auswertungen)."""
        if self._state is not None:
            yield self._state
        yield from self._frames

    def poll_inputs(self, pl: PlayerState) -> bool:
        return False  # Aufnahme hat nur 5 Messpunkte pro Sekunde, die liefert poll()

    def poll(self) -> RaceState | None:
        now = time.monotonic()
        if self._state is None:
            self._state = next(self._frames, None)
            if self._state is None:
                self.finished = True
                return None
        if self._rec_t0 is None:
            self._rec_t0 = self._state.wall_time
            self._wall_t0 = now
        target = self._rec_t0 + (now - self._wall_t0) * self.speed
        while True:
            if self._next is None:
                self._next = next(self._frames, None)
                if self._next is None:
                    self.finished = True
                    self.status = "Wiedergabe beendet"
                    break
            if self._next.wall_time > target:
                break
            self._state = self._next
            self._next = None
        return self._state
