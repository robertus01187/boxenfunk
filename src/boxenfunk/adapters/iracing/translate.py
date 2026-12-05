"""Übersetzt einen iRacing-Momentzustand in das gemeinsame Datenmodell ``RaceState``.

Eingabe ist das Dict aus ``recorder.iracing_snapshot.snapshot()`` (Live) bzw. das, was der
``DeltaDecoder`` aus einer Aufnahme wieder zusammensetzt, plus die Session-Infos (YAML von
iRacing: Strecke, Sessions, Fahrerliste). Gleiche Übersetzung für Live und Aufnahme.

TinyPedal kann selbst kein iRacing. Übernommen ist deshalb TinyPedals Aufbau (ein Leser je Spiel,
dahinter dieselben Rechnungen für alle Spiele) und für jede Größe das iRacing-Gegenstück der
LMU-Werte, die TinyPedal liest. Die wichtigsten Gegenstücke:

* Relative: ``CarIdxEstTime`` (geschätzte Zeit seit Start/Ziel) entspricht ``mTimeIntoLap``,
  ``CarClassEstLapTime`` der eigenen Klasse entspricht ``mEstimatedLapTime``. So rechnet auch
  iRacings eigene Relative-Box.
* Abstand zum Führenden: ``CarIdxF2Time`` (im Rennen Zeit hinter dem Führenden, sonst Bestzeit).
* Reifen: iRacing liefert Temperatur und Abnutzung nur nach einem Boxenstopp, nicht während der
  Fahrt. Diese Werte bleiben deshalb leer.

Was iRacing nicht hat, bleibt ``None`` (VE, Box angefordert, Bremsen-Temperatur, Reifendruck
während der Fahrt, Track-Limits-Punkte, Abstand des Spiels zum Auto vor/hinter mir).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

from boxenfunk.adapters.lmu.translate import brand_of
from boxenfunk.model.race_state import (
    CarState,
    Phase,
    PitState,
    PlayerState,
    RaceState,
    SessionKind,
)

# irsdk_TrkLoc (CarIdxTrackSurface)
NOT_IN_WORLD = -1
IN_PIT_STALL = 1

# irsdk_Flags (SessionFlags / CarIdxSessionFlags)
FLAG_CHECKERED = 0x0001
FLAG_RED = 0x0010
FLAG_YELLOW = 0x0008
FLAG_BLUE = 0x0020
FLAG_YELLOW_WAVING = 0x0100
FLAG_CAUTION = 0x4000
FLAG_CAUTION_WAVING = 0x8000
FLAG_BLACK = 0x10000
FLAG_DISQUALIFY = 0x20000

# irsdk_SessionState
_STATES = {
    0: Phase.GARAGE,  # ungültig
    1: Phase.GARAGE,  # Einsteigen
    2: Phase.GARAGE,  # Aufwärmen
    3: Phase.FORMATION,  # Einführungsrunde
    4: Phase.GRUEN,
    5: Phase.ENDE,  # Karo-Flagge
    6: Phase.ENDE,  # Auslaufen
}

_SESSION_TYPES = {
    "practice": SessionKind.TRAINING,
    "open practice": SessionKind.TRAINING,
    "offline testing": SessionKind.TRAINING,
    "lone qualify": SessionKind.QUALI,
    "open qualify": SessionKind.QUALI,
    "qualify": SessionKind.QUALI,
    "warmup": SessionKind.WARMUP,
    "race": SessionKind.RENNEN,
    "heat race": SessionKind.RENNEN,
    "consolation": SessionKind.RENNEN,
    "feature": SessionKind.RENNEN,
}

# Erste Wörter der iRacing-Autonamen, die anders heißen als die Logo-Namen
_BRANDS = {
    "chevrolet": "corvette",
    "mercedes-amg": "mercedes",
    "aston": "astonmartin",
    "mclaren": "mclaren",
    "vw": "volkswagen",
    "global": "mazda",  # „Global Mazda MX-5 Cup“
}

# Reifen-Reihenfolge wie im Modell: vorne links, vorne rechts, hinten links, hinten rechts
_WHEELS = ("LF", "RF", "LR", "RR")

_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


def _num(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return f


def _lap_time(v: Any) -> float | None:
    """iRacing meldet „keine Zeit“ als −1 oder 0."""
    f = _num(v)
    return f if f is not None and f > 0 else None


def _unit_value(text: Any) -> float | None:
    """Zahl aus einem Text wie „3.1442 km“ oder „480.0000 sec“."""
    if isinstance(text, int | float):
        return float(text)
    m = _NUMBER.search(str(text or ""))
    return float(m.group()) if m else None


def brand(car_name: str) -> str:
    first = car_name.strip().split(" ", 1)[0].lower() if car_name.strip() else ""
    if first in _BRANDS:
        return _BRANDS[first]
    return brand_of(car_name)


def session_kind(session_type: str) -> SessionKind:
    return _SESSION_TYPES.get(session_type.strip().lower(), SessionKind.UNBEKANNT)


def current_session(si: dict[str, Any], num: Any) -> dict[str, Any]:
    for ses in (si.get("SessionInfo") or {}).get("Sessions") or []:
        if isinstance(ses, dict) and ses.get("SessionNum") == num:
            return ses
    return {}


def track_length(si: dict[str, Any]) -> float:
    w = si.get("WeekendInfo") or {}
    km = _unit_value(w.get("TrackLength"))
    return km * 1000.0 if km else 0.0


def phase_of(state: Any, flags: int) -> Phase:
    if flags & FLAG_RED:
        return Phase.ROT
    phase = _STATES.get(int(state or 0), Phase.GARAGE)
    if phase == Phase.GRUEN and flags & (FLAG_CAUTION | FLAG_CAUTION_WAVING):
        return Phase.GELB
    return phase


@dataclass
class _CarMemory:
    on_pit_road: bool = False
    pit_stops: int = 0
    lap_pct: float | None = None
    time: float | None = None
    speed: float = 0.0
    laps: int = 0


@dataclass
class IRacingTranslator:
    """Übersetzt Momentzustände nacheinander und merkt sich, was iRacing nicht direkt meldet
    (Anzahl Boxenbesuche, Tempo der Gegner)."""

    session_info: dict[str, Any] = field(default_factory=dict)
    _cars: dict[str, _CarMemory] = field(default_factory=dict)
    _session: tuple | None = None

    def set_session_info(self, si: dict[str, Any] | None) -> None:
        if si:
            self.session_info = si

    def translate(self, snap: dict[str, Any], si: dict[str, Any] | None = None) -> RaceState:
        self.set_session_info(si)
        si = self.session_info
        i = snap.get("i", {})
        flags = int(i.get("SessionFlags") or 0)
        ses_num = i.get("SessionNum")
        ses = current_session(si, ses_num)
        kind = session_kind(str(ses.get("SessionType") or ses.get("SessionName") or ""))
        now = _num(i.get("SessionTime")) or 0.0
        key = ((si.get("WeekendInfo") or {}).get("SubSessionID"), ses_num)
        if key != self._session:
            self._session = key
            self._cars = {}

        player_idx = i.get("PlayerCarIdx")
        if player_idx is None:
            player_idx = (si.get("DriverInfo") or {}).get("DriverCarIdx")
        player_id = str(player_idx) if player_idx is not None else None
        tl = track_length(si)
        race = kind == SessionKind.RENNEN
        state = int(i.get("SessionState") or 0)

        cars: list[CarState] = []
        my_class_lap: float | None = None
        for cid, c in snap.get("c", {}).items():
            s = c.get("s", {})
            v = c.get("v", {})
            if v.get("CarIsPaceCar") or v.get("IsSpectator") or not v.get("UserName"):
                continue
            car = self._car(cid, s, v, tl, now, race, state)
            if cid == player_id:
                car.is_player = True
                my_class_lap = _lap_time(v.get("CarClassEstLapTime"))
                # Eigenes Tempo kennt iRacing genau (Gegner: aus der Streckenposition geschätzt)
                spd = _num(i.get("Speed"))
                if spd is not None and i.get("IsOnTrackCar", i.get("IsOnTrack")):
                    car.speed = spd
                if i.get("IsInGarage"):
                    car.in_garage = True
            cars.append(car)

        # Relative wie in iRacing: Zeit seit Start/Ziel aller Autos, Runde = Schätzzeit meiner Klasse
        if my_class_lap:
            for car in cars:
                car.est_lap_time = my_class_lap

        _order(cars, race)
        _gaps(cars, race)

        player = None
        spectating = False
        me = next((c for c in cars if c.car_id == player_id), None)
        if me is not None:
            driving = bool(i.get("IsOnTrack")) or bool(i.get("IsOnTrackCar"))
            # Teamrennen: Teamkollege fährt mein Auto, ich schaue zu (Auto auf der Strecke,
            # ich selbst nicht im Auto)
            spectating = not driving and not me.in_garage and not i.get("IsInGarage")
            if not spectating:
                player = self._player(i, si, me)
        elif player_id is not None:
            player_id = None

        return RaceState(
            sim="iRacing",
            wall_time=float(snap.get("t") or 0.0),
            session_kind=kind,
            session_no=1,
            session_time=now,
            session_end=_session_end(i),
            max_laps=_max_laps(i),
            phase=phase_of(state, flags),
            track=str((si.get("WeekendInfo") or {}).get("TrackDisplayName") or ""),
            track_length=tl,
            air_temp=_num(i.get("AirTemp")),
            track_temp=_num(i.get("TrackTemp")),
            wetness=_wetness(i.get("TrackWetness")),
            rain=_num(i.get("Precipitation")),
            sector_yellow=bool(flags & (FLAG_YELLOW | FLAG_YELLOW_WAVING)),
            humidity=_num(i.get("RelativeHumidity")),
            wind_speed=_num(i.get("WindVel")),
            wind_dir=_num(i.get("WindDir")),
            sky=_sky(i.get("Skies"), _num(i.get("Precipitation"))),
            grip=_grip(ses.get("SessionTrackRubberState")),
            incident_limit=_incident_limit(si),
            sector_starts=_sector_starts(si),
            cars=cars,
            player=player,
            player_id=player_id,
            spectating=spectating,
            replay=bool(i.get("IsReplayPlaying")),
            garage=bool(i.get("IsInGarage")),
        )

    # -- einzelne Teile --

    def _car(
        self,
        cid: str,
        s: dict[str, Any],
        v: dict[str, Any],
        tl: float,
        now: float,
        race: bool,
        state: int,
    ) -> CarState:
        mem = self._cars.setdefault(cid, _CarMemory())
        surface = s.get("CarIdxTrackSurface")
        pct = _num(s.get("CarIdxLapDistPct"))
        on_road = bool(s.get("CarIdxOnPitRoad"))
        res = v.get("res") or {}
        if on_road and not mem.on_pit_road and surface != NOT_IN_WORLD:
            mem.pit_stops += 1  # Einfahrt in die Boxengasse (wie mNumPitstops ungefähr)
        mem.on_pit_road = on_road
        # Tempo aus der Streckenposition (für Gegner liefert iRacing keins)
        if pct is not None and pct >= 0 and tl > 0:
            if mem.lap_pct is not None and mem.time is not None and now > mem.time:
                d = (pct - mem.lap_pct) % 1.0
                if d < 0.5:
                    mem.speed = d * tl / (now - mem.time)
            mem.lap_pct, mem.time = pct, now
        flags = int(s.get("CarIdxSessionFlags") or 0)
        name = str(v.get("CarScreenName") or "")
        laps = int(s.get("CarIdxLapCompleted") if s.get("CarIdxLapCompleted") is not None else -1)
        # −1 = Auto nicht (mehr) auf der Strecke, z. B. nach dem Aussteigen: letzten Stand behalten
        if laps < 0:
            laps = mem.laps or int(res.get("LapsComplete") or 0)
        mem.laps = laps
        out = str(res.get("ReasonOutStr") or "Running")
        return CarState(
            car_id=cid,
            driver=str(v.get("UserName") or ""),
            number=str(v.get("CarNumber") or ""),
            team=str(v.get("TeamName") or ""),
            model=name,
            brand=brand(name),
            car_class=str(v.get("CarClassShortName") or name),
            position=int(s.get("CarIdxPosition") or 0),
            class_position=int(s.get("CarIdxClassPosition") or 0),
            laps=laps,
            lap_dist=(pct * tl) if pct is not None and pct >= 0 else 0.0,
            # Wer die Strecke verlassen hat, verliert die Live-Werte; die Wertung kennt sie noch
            best_lap=_lap_time(s.get("CarIdxBestLapTime")) or _lap_time(res.get("FastestTime")),
            last_lap=_lap_time(s.get("CarIdxLastLapTime")) or _lap_time(res.get("LastTime")),
            gap_leader=_lap_time(s.get("CarIdxF2Time")) if race else None,
            est_lap_time=_lap_time(v.get("CarClassEstLapTime")),
            time_into_lap=_num(s.get("CarIdxEstTime")) if surface != NOT_IN_WORLD else None,
            in_pits=on_road or surface == IN_PIT_STALL,
            in_garage=surface == NOT_IN_WORLD,
            pit_state=PitState.STEHT if surface == IN_PIT_STALL else PitState.KEINER,
            pit_stops=mem.pit_stops,
            penalties=1 if flags & FLAG_BLACK else 0,
            finished=race and state >= 5 and bool(flags & FLAG_CHECKERED),
            dnf=out not in ("Running", "") or bool(flags & FLAG_DISQUALIFY),
            speed=mem.speed,
            blue_flag=bool(flags & FLAG_BLUE),
            irating=int(v["IRating"]) if isinstance(v.get("IRating"), int | float) else None,
            license=str(v.get("LicString") or ""),
            license_color=_lic_color(v.get("LicColor")),
            country=str(v.get("FlairName") or ""),
        )

    def _player(self, i: dict[str, Any], si: dict[str, Any], me: CarState) -> PlayerState:
        d = si.get("DriverInfo") or {}
        cap = _num(d.get("DriverCarFuelMaxLtr"))
        pct = _num(d.get("DriverCarMaxFuelPct"))
        if cap is not None and pct:
            cap *= pct
        fuel = _num(i.get("FuelLevel"))
        compound = ""
        idx = i.get("PlayerTireCompound")
        for t in d.get("DriverTires") or []:
            if isinstance(t, dict) and t.get("TireIndex") == idx:
                compound = str(t.get("TireCompoundType") or "")
        me.fuel, me.fuel_capacity, me.tyre_compound = fuel, cap, compound
        rpm_max = max(
            _num(d.get("DriverCarRedLine")) or 0.0,
            _num(i.get("PlayerCarSLBlinkRPM")) or _num(d.get("DriverCarSLBlinkRPM")) or 0.0,
        )
        bias = _num(i.get("dcBrakeBias"))
        p = PlayerState(
            throttle=_num(i.get("Throttle")) or 0.0,
            brake=_num(i.get("Brake")) or 0.0,
            clutch=None,
            steering=None,
            gear=int(i.get("Gear") or 0),
            speed_kmh=(_num(i.get("Speed")) or 0.0) * 3.6,
            rpm=_num(i.get("RPM")) or 0.0,
            rpm_max=rpm_max,
            abs_active=bool(i.get("BrakeABSactive")),
            tc_active=None,  # meldet iRacing nicht
            delta_best=(
                _num(i.get("LapDeltaToBestLap")) if i.get("LapDeltaToBestLap_OK") else None
            ),
            lap_time_current=_num(i.get("LapCurrentLapTime")),
            fuel=fuel,
            fuel_capacity=cap,
            tyre_compound=compound,
            water_temp=_num(i.get("WaterTemp")),
            oil_temp=_num(i.get("OilTemp")),
            # Viele Autos melden die Bremsbalance vorne in %, manche nur eine Verstellung
            brake_bias=bias if bias is not None and 30.0 < bias < 80.0 else None,
            input_time=_num(i.get("SessionTime")),
            gear_max=int(d["DriverCarGearNumForward"])
            if isinstance(d.get("DriverCarGearNumForward"), int)
            else None,
            limiter=bool(int(i.get("EngineWarnings") or 0) & ENGINE_PIT_LIMITER),
            shift_first=_num(i.get("PlayerCarSLFirstRPM")) or _num(d.get("DriverCarSLFirstRPM")),
            shift_rpm=_num(i.get("PlayerCarSLShiftRPM")) or _num(d.get("DriverCarSLShiftRPM")),
            shift_blink=_num(i.get("PlayerCarSLBlinkRPM")) or _num(d.get("DriverCarSLBlinkRPM")),
            incidents=(
                int(i["PlayerCarMyIncidentCount"])
                if isinstance(i.get("PlayerCarMyIncidentCount"), int)
                else None
            ),
        )
        # Boxenmenü (PitSvFlags: 0x01–0x08 Reifen, 0x10 Tanken; PitSvFuel = Liter)
        flags = i.get("PitSvFlags")
        if isinstance(flags, int):
            p.pit_menu_tyres = bool(flags & 0x0F)
            p.pit_menu_fuel = (_num(i.get("PitSvFuel")) or 0.0) if flags & 0x10 else 0.0
        read_inputs(i, p)
        return p


def read_inputs(i: Any, p: PlayerState) -> None:
    """Pedale, Lenkung, Gang, Tempo direkt aus den Live-Werten (``i`` = Dict oder irsdk)."""

    def get(name: str) -> Any:
        try:
            return i[name]
        except (KeyError, TypeError, IndexError):
            return None

    p.throttle = _num(get("Throttle")) or 0.0
    p.brake = _num(get("Brake")) or 0.0
    clutch = _num(get("Clutch"))  # iRacing: 1 = eingekuppelt, Pedal also umgekehrt
    p.clutch = None if clutch is None else max(0.0, min(1.0, 1.0 - clutch))
    angle = _num(get("SteeringWheelAngle"))  # Bogenmaß, positiv = links
    half = _num(get("SteeringWheelAngleMax"))  # halber Lenkeinschlag
    p.steering = None if angle is None or not half else max(-1.0, min(1.0, -angle / half))
    p.gear = int(get("Gear") or 0)
    p.speed_kmh = (_num(get("Speed")) or 0.0) * 3.6
    p.rpm = _num(get("RPM")) or 0.0
    warn = get("EngineWarnings")
    if warn is not None:
        p.limiter = bool(int(warn) & ENGINE_PIT_LIMITER)
    p.abs_active = bool(get("BrakeABSactive"))
    if get("LapDeltaToBestLap_OK"):
        p.delta_best = _num(get("LapDeltaToBestLap"))


def _order(cars: list[CarState], race: bool) -> None:
    """Nach Platz sortieren. Autos ohne Platz (z. B. vor der ersten Runde) hinten anhängen und
    durchnummerieren, damit Standings und Relative sie trotzdem zeigen."""
    placed = sorted((c for c in cars if c.position > 0), key=lambda c: c.position)
    rest = [c for c in cars if c.position <= 0]
    if race:
        rest.sort(key=lambda c: (-(c.laps + (c.lap_dist or 0.0) * 1e-9), int(c.car_id)))
    else:
        rest.sort(key=lambda c: (c.best_lap or 1e9, int(c.car_id)))
    cars[:] = placed + rest
    per_class: dict[str, int] = {}
    for n, car in enumerate(cars, 1):
        car.position = n
        per_class[car.car_class] = per_class.get(car.car_class, 0) + 1
        car.class_position = per_class[car.car_class]


def _gaps(cars: list[CarState], race: bool) -> None:
    """Abstand zum Führenden und zum Auto davor (Gesamtwertung)."""
    if not cars:
        return
    leader = cars[0]
    if not race:
        # Training/Quali: Abstand der Bestzeiten (wie LMU)
        for car in cars:
            if car.best_lap and leader.best_lap:
                car.gap_leader = car.best_lap - leader.best_lap
    prev: CarState | None = None
    for car in cars:
        car.laps_behind_leader = max(0, leader.laps - car.laps) if race else 0
        if car is leader:
            car.gap_leader = 0.0
        if prev is not None and car.gap_leader is not None and prev.gap_leader is not None:
            car.gap_ahead = max(0.0, car.gap_leader - prev.gap_leader)
            car.laps_behind_ahead = max(0, prev.laps - car.laps) if race else 0
        prev = car


def _session_end(i: dict[str, Any]) -> float | None:
    total = _num(i.get("SessionTimeTotal"))
    # „unbegrenzt“ meldet iRacing als sehr große Zahl
    return total if total and 0 < total < 400000 else None


def _max_laps(i: dict[str, Any]) -> int | None:
    laps = i.get("SessionLapsTotal")
    return laps if isinstance(laps, int) and 0 < laps < 32767 else None


def _wetness(v: Any) -> float | None:
    """irsdk_TrackWetness: 1 trocken … 7 extrem nass (0 = unbekannt) → 0–1."""
    w = _num(v)
    if not w:
        return None
    return max(0.0, min(1.0, (w - 1) / 6))


ENGINE_PIT_LIMITER = 0x10  # irsdk_EngineWarnings: pitSpeedLimiter

# iRacing Skies: 0 klar, 1 teils bewölkt, 2 überwiegend bewölkt, 3 bedeckt → Stufen wie
# TinyPedal cloud_coverage (0 klar … 4 bedeckt, ab 5 Regen)
_SKY = {0: 0, 1: 2, 2: 3, 3: 4}


def _sky(v: Any, rain: float | None) -> int | None:
    if not isinstance(v, int) or v not in _SKY:
        return None
    if rain is not None and rain > 0:
        return rain_sky(rain)
    return _SKY[v]


def rain_sky(rain: float) -> int:
    """Regenstärke 0–1 → Himmel-Stufe 5–10 (Schwellen wie TinyPedal ``cloud_coverage``)."""
    for lim, k in ((0.10, 5), (0.15, 6), (0.20, 7), (0.40, 8), (0.60, 9)):
        if rain <= lim:
            return k
    return 10


def _grip(v: Any) -> str:
    """SessionTrackRubberState (z. B. "low usage", "carry over") → Grip-Stufe."""
    t = str(v or "").lower()
    if not t:
        return ""
    if "carry" in t:
        return "alt"
    if "clean" in t:
        return "gruen"
    if "low" in t:
        return "niedrig"
    if "moderate" in t:
        return "mittel"
    if "max" in t:
        return "voll"
    return "hoch"


def _incident_limit(si: dict[str, Any]) -> int | None:
    opts = (si.get("WeekendInfo") or {}).get("WeekendOptions") or {}
    v = opts.get("IncidentLimit")
    return v if isinstance(v, int) and v > 0 else None


def _sector_starts(si: dict[str, Any]) -> list[float]:
    out = []
    for sec in (si.get("SplitTimeInfo") or {}).get("Sectors") or []:
        v = _num(sec.get("SectorStartPct")) if isinstance(sec, dict) else None
        if v is not None and 0 <= v < 1:
            out.append(v)
    return sorted(out) if len(out) >= 2 else []


def _lic_color(v: Any) -> str:
    """LicColor (Zahl 0xRRGGBB) → "#rrggbb"."""
    if isinstance(v, int) and v >= 0:
        return f"#{v & 0xFFFFFF:06x}"
    return ""
