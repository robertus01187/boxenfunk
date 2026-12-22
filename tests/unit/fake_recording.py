"""Schreibt eine künstliche LMU-Aufnahme eines Rennens mit Boxenstopps.

Auch direkt aufrufbar (Test der fertigen exe): ``python fake_recording.py ORDNER``.
"""

from __future__ import annotations

import sys
from pathlib import Path

from fake_lmu import FakeLmu

from boxenfunk.recorder.recorder import Recorder


def record(folder: Path, minutes: float = 70, step: float = 1.0) -> Path:
    fake = FakeLmu()
    fake.data.scoring.scoringInfo.mEndET = 3 * 3600
    now = [1_700_000_000.0]
    rec = Recorder(fake, folder, clock=lambda: now[0], log=lambda _m: None, rotate_s=1e9)
    for _ in range(int(minutes * 60 / step)):
        fake.tick(step)
        now[0] += step
        rec.step()
    rec.close()
    return next(Path(folder).glob("*.jsonl.gz"))


if __name__ == "__main__":
    print(record(Path(sys.argv[1])))
