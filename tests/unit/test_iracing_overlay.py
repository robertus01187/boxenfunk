"""iRacing im Overlay: Übersetzung ins gemeinsame Datenmodell, Live-Quelle, Wiedergabe einer
Aufnahme und automatische Wahl des laufenden Spiels."""

from __future__ import annotations

from pathlib import Path

from fake_iracing import FakeIRacing

from boxenfunk.adapters.iracing.sdk import IRacingSource
from boxenfunk.adapters.iracing.translate import IRacingTranslator, brand, phase_of
from boxenfunk.adapters.sources import AutoLiveSource, IRacingLiveSource, ReplaySource
from boxenfunk.core.tracker import SessionTracker
from boxenfunk.model.race_state import Phase, PlayerState, SessionKind
from boxenfunk.overlay.widgets import ALL_OVERLAYS
from boxenfunk.recorder import iracing_recorder


def _live(sim: FakeIRacing) -> IRacingLiveSource:
    return IRacingLiveSource(IRacingSource(ir=sim.ir))


def _run(src, sim: FakeIRacing, seconds: float, hz: float = 5.0):
    st = None
    for _ in range(int(seconds * hz)):
        sim.tick(1.0 / hz)
        st = src.poll() or st
    return st


def test_live_source_translates_race():
    sim = FakeIRacing()
    src = _live(sim)
    st = _run(src, sim, 300)
    assert st is not None and st.sim == "iRacing"
    assert src.status.startswith("iRacing verbunden")
    assert st.session_kind == SessionKind.RENNEN
    assert st.track == "Circuit de Spa-Francorchamps"
    assert st.track_length == 7004.0
    # Pace-Car fehlt, alle 7 Autos da, nach Platz sortiert, Klassenplätze stimmen
    assert len(st.cars) == 7
    assert [c.position for c in st.cars] == list(range(1, 8))
    assert {c.car_class for c in st.cars} == {"LMP2", "GT3"}
    for cls in ("LMP2", "GT3"):
        assert [c.class_position for c in st.cars if c.car_class == cls] == list(
            range(1, 1 + sum(c.car_class == cls for c in st.cars))
        )
    me = st.player_car()
    assert me is not None and me.driver == "Robert Test"
    assert st.player is not None and st.player.fuel is not None
    # Kein VE in iRacing
    assert all(c.energy is None for c in st.cars)
    # Relative wie in iRacing: Zeit seit Start/Ziel der Autos
    tr = SessionTracker()
    tr.update(st)
    rel = tr.relative(st)
    assert any(e.car.car_id == me.car_id for e in rel)
    assert all(-60 < e.gap < 60 for e in rel)


def test_pit_visit_is_counted():
    sim = FakeIRacing()
    src = _live(sim)
    st = _run(src, sim, 450)  # eigener Stopp nach Runde 3
    me = st.player_car()
    assert me.pit_stops == 1


def test_inputs_fast_path_reads_pedals():
    sim = FakeIRacing()
    src = _live(sim)
    _run(src, sim, 5)
    pl = PlayerState()
    sim.tick(0.2)
    assert src.poll_inputs(pl)
    assert pl.speed_kmh == 60.0 * 3.6


def test_waits_when_game_not_running():
    sim = FakeIRacing()
    sim.ir.running = False
    src = _live(sim)
    assert _run(src, sim, 3) is None
    assert "Warte auf iRacing" in src.status


def test_spectating_teammate_driving():
    sim = FakeIRacing()
    src = _live(sim)
    _run(src, sim, 20)
    sim.on_track = False  # ich sitze nicht im Auto, das Auto fährt aber (Teamkollege)
    st = _run(src, sim, 2)
    assert st.spectating
    assert st.player is None
    assert st.player_car() is not None


def test_replay_of_iracing_recording(tmp_path: Path):
    class Clock:
        t = 1_700_000_000.0

        def __call__(self):
            return self.t

    sim = FakeIRacing()
    clock = Clock()
    rec = iracing_recorder.IRacingRecorder(
        IRacingSource(ir=sim.ir, clock=clock), tmp_path, clock=clock, log=lambda m: None
    )
    for _ in range(600):
        sim.tick(0.2)
        clock.t += 0.2
        rec.step()
    rec.close()
    frames = list(ReplaySource(tmp_path).frames())
    assert len(frames) > 100
    assert all(f.sim == "iRacing" for f in frames)
    assert frames[-1].player_car().driver == "Robert Test"
    tr = SessionTracker()
    for f in frames:
        tr.update(f)
    assert tr.player.laps  # eigene Runden mit Spritverbrauch
    assert any(lap.fuel and lap.fuel > 0 for lap in tr.player.laps)


def test_overlays_paint_with_iracing(qtbot):
    sim = FakeIRacing()
    src = _live(sim)
    tr = SessionTracker()
    st = None
    for _ in range(1000):
        sim.tick(0.2)
        st = src.poll() or st
        if st is not None:
            tr.update(st)
    for cls in ALL_OVERLAYS:
        o = cls()
        qtbot.addWidget(o)
        o.set_data(st, tr)
        assert not o.grab().isNull()


class _Stub:
    def __init__(self, sim: str) -> None:
        self.sim = sim
        self.state = None
        self.status = f"Warte auf {sim} …"
        self.polls = 0

    def poll(self):
        self.polls += 1
        return self.state

    def poll_inputs(self, pl):
        return self.sim == "iRacing"


def test_auto_source_picks_running_game():
    lmu, ir = _Stub("LMU"), _Stub("iRacing")
    auto = AutoLiveSource(lmu=lmu, iracing=ir)
    assert auto.poll() is None
    assert "LMU oder iRacing" in auto.status
    ir.state = "iracing-daten"
    assert auto.poll() == "iracing-daten" and auto.sim == "iRacing"
    assert auto.poll_inputs(PlayerState())
    # Wechsel: iRacing aus, LMU an
    ir.state, lmu.state = None, "lmu-daten"
    assert auto.poll() == "lmu-daten" and auto.sim == "LMU"
    assert not auto.poll_inputs(PlayerState())


def test_helpers():
    assert brand("Porsche 911 Cup (992.2)") == "porsche"
    assert brand("Chevrolet Corvette Z06 GT3.R") == "corvette"
    assert brand("Mercedes-AMG GT3 2020") == "mercedes"
    assert phase_of(4, 0) == Phase.GRUEN
    assert phase_of(4, 0x4000) == Phase.GELB
    assert phase_of(4, 0x10) == Phase.ROT
    assert phase_of(5, 0) == Phase.ENDE
    assert phase_of(1, 0) == Phase.GARAGE
    tr = IRacingTranslator()
    st = tr.translate({"i": {}, "c": {}}, {})
    assert st.cars == [] and st.player is None
