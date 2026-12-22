"""Aufnahmen finden, zu Rennen zusammenfassen und auswerten.

Der Recorder schreibt jede Stunde eine neue Datei (``…_teil01``, ``…_teil02``). Alle Teile mit
demselben Zeitstempel gehören zusammen. Das Auswerten läuft in einem eigenen Prozess
(``Boxenfunk.exe --auswerten``), damit die Overlays dabei nicht ruckeln.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from boxenfunk.core.teamcar import TeamCar
from boxenfunk.engineer import bericht
from boxenfunk.engineer.sammler import Collector
from boxenfunk.model.race_state import RaceState

STEP = 2  # jeden zweiten Messpunkt übersetzen (0,4 s), das reicht für Runden und Stopps
_NAME = re.compile(r"^(?P<sim>.+?)_(?P<d>\d{4}-\d\d-\d\d)_(?P<t>\d\d-\d\d-\d\d)_teil(?P<n>\d+)$")


@dataclass
class Recording:
    label: str  # "15.11.2026, 10:00 · LMU · 7 Teile"
    files: list[Path]
    stamp: str
    size: int

    @property
    def report_name(self) -> str:
        return f"Renningenieur_{self.stamp}.html"


def find(folders: list[Path]) -> list[Recording]:
    """Alle Aufnahmen in den Ordnern, neueste zuerst."""
    groups: dict[tuple[str, str], list[Path]] = {}
    for folder in folders:
        if not folder.is_dir():
            continue
        for f in folder.glob("*.jsonl.gz"):
            m = _NAME.match(f.name[: -len(".jsonl.gz")])
            if m:
                groups.setdefault((f"{m['d']}_{m['t']}", m["sim"]), []).append(f)
    out = []
    for (stamp, sim), files in sorted(groups.items(), reverse=True):
        files.sort(key=lambda p: int(_NAME.match(p.name[: -len(".jsonl.gz")])["n"]))
        when = datetime.strptime(stamp, "%Y-%m-%d_%H-%M-%S")
        size = sum(f.stat().st_size for f in files)
        parts = "1 Teil" if len(files) == 1 else f"{len(files)} Teile"
        out.append(
            Recording(
                f"{when:%d.%m.%Y, %H:%M} Uhr · {sim} · {parts} · {size / 1e6:.0f} MB",
                files, stamp, size,
            )
        )  # fmt: skip
    return out


def states(files: list[Path], progress: Callable[[float], None] | None = None):
    """Messpunkte einer Aufnahme als ``RaceState`` (jeder ``STEP``-te)."""
    from boxenfunk.adapters.iracing.translate import IRacingTranslator
    from boxenfunk.adapters.lmu.translate import to_race_state
    from boxenfunk.recorder.delta import DeltaDecoder
    from boxenfunk.recorder.files import read_lines

    dec = DeltaDecoder()
    iracing: IRacingTranslator | None = None
    total = sum(f.stat().st_size for f in files) or 1
    done = 0
    for f in files:
        n = 0
        for line in read_lines(f):
            if line.get("typ"):
                if line.get("sim") == "iRacing":
                    iracing = iracing or IRacingTranslator()
                continue
            si = line.pop("si", None)
            st = dec.apply(line)
            if iracing is not None:
                iracing.set_session_info(si)
            n += 1
            if st is None or not st["c"] or n % STEP:
                continue
            yield iracing.translate(st) if iracing is not None else to_race_state(st)
        done += f.stat().st_size
        if progress is not None:
            progress(done / total)


def collect(source, team: dict | None = None) -> Collector:
    col = Collector()
    tc = TeamCar(team)
    st: RaceState
    for st in source:
        col.update(tc.apply(st))
    return col


def analyse(
    files: list[Path],
    target: Path,
    team: dict | None = None,
    progress: Callable[[float], None] | None = None,
) -> Path:
    race = collect(states(files, progress), team).best_race()
    if race is None:
        raise ValueError(
            "In dieser Aufnahme ist kein Rennen mit deinem Auto (mindestens zwei Runden)."
        )
    return bericht.write(bericht.build(race), target)


def run_cli(files: list[str], target: str, team_id: str = "", team: str = "") -> int:
    """Aufruf im eigenen Prozess. Fortschritt und Fehler stehen in ``<Ziel>.status``."""
    path = Path(target)
    status = path.with_name(path.name + ".status")

    def note(msg: str) -> None:
        tmp = status.with_name(status.name + ".neu")
        try:
            tmp.write_text(msg, encoding="utf-8")
            os.replace(tmp, status)
        except OSError:
            pass  # wird gerade gelesen; der nächste Stand kommt gleich

    path.parent.mkdir(parents=True, exist_ok=True)
    note("0")
    try:
        saved = {"id": team_id, "team": team} if team_id else None
        analyse([Path(f) for f in files], path, saved, lambda x: note(f"{x * 100:.0f}"))
    except Exception as e:
        note(f"Fehler: {e}")
        return 1
    note("fertig")
    return 0
