"""Erfundenes Rennen für die Vorschau in den Einstellungen („Bearbeiten“).

So sieht man, was jede Einstellung bewirkt, auch wenn LMU nicht läuft. Die Werte sind
Beispiele (14 Autos in zwei Klassen, du im Porsche #397), sie laufen weiter wie ein echtes
Rennen: Runden, Verbrauch, Pedale, Boxenstopps, Gelb und Blau.
"""

from __future__ import annotations

import math
import random

from boxenfunk.core.tracker import SessionTracker
from boxenfunk.model.race_state import (
    CarState,
    Phase,
    PitState,
    PlayerState,
    RaceState,
    SessionKind,
)

L = 5412.0  # Bahrain
CARS = (
    # Fahrer, Nummer, Marke, Modell, Klasse, Rundenzeit
    ("Kenji Morita", "7", "toyota", "Toyota GR010", "Hyper", 112.1),
    ("Luca Bianchi", "51", "ferrari", "Ferrari 499P", "Hyper", 112.4),
    ("Anna Svensson", "6", "porsche", "Porsche 963", "Hyper", 112.8),
    ("Pierre Lambert", "35", "alpine", "Alpine A424", "Hyper", 113.1),
    ("Marco Rossi", "50", "ferrari", "Ferrari 499P", "Hyper", 113.6),
    ("Lena Hoffmann", "92", "porsche", "Porsche 911 GT3 R LMGT3", "GT3", 124.2),
    ("Jean-Baptiste Delacroix", "31", "bmw", "BMW M4 LMGT3", "GT3", 124.5),
    ("Sofia Rinaldi", "54", "ferrari", "Ferrari 296 LMGT3", "GT3", 124.7),
    ("Du", "397", "porsche", "Porsche 911 GT3 R LMGT3", "GT3", 124.9),
    ("Tom Berger", "87", "lexus", "Lexus RC F LMGT3", "GT3", 125.0),
    ("Mia Novak", "81", "corvette", "Corvette Z06 LMGT3.R", "GT3", 125.3),
    ("Ole Jensen", "77", "ford", "Ford Mustang LMGT3", "GT3", 125.6),
    ("Ryo Tanaka", "88", "mclaren", "McLaren 720S LMGT3 Evo", "GT3", 125.9),
    ("Sam Carter", "27", "astonmartin", "Aston Martin Vantage LMGT3", "GT3", 126.3),
)
PLAYER = 8
PIT_CAR = 11  # fährt regelmäßig an die Box (Box-Anzeige)
REQ_CAR = 6  # hat die Box angefordert
PEN_CAR = 12  # hat eine offene Strafe


class DemoRace:
    def __init__(
        self,
        warmup_laps: float = 4.2,
        kind: SessionKind = SessionKind.RENNEN,
        game: str = "lmu",
    ) -> None:
        self.kind = kind
        self.lmu = game != "iracing"  # iRacing: keine VE, kein „Box angefordert“, keine Reifendaten
        self.rng = random.Random(397)
        self.tracker = SessionTracker()
        self.t = 0.0
        self.cars = []
        for i, (drv, num, brand, model, cls, lap) in enumerate(CARS):
            self.cars.append(
                {
                    "i": i,
                    "drv": drv,
                    "num": num,
                    "brand": brand,
                    "model": model,
                    "cls": cls,
                    "base": lap,
                    "lap_t": lap,
                    "prog": -i * 0.035,  # Runden seit Start (Startaufstellung versetzt)
                    "laps": 0,
                    "last": None,
                    "best": None,
                    "lap_start": 0.0,
                    "pit_until": -1.0,
                    "pit_from": -1.0,
                    "stops": 0,
                }
            )
        self.fuel = 88.0
        self.energy = 0.98
        self.wear = [0.94, 0.93, 0.96, 0.95]
        self.state: RaceState | None = None
        # Ein paar Runden im Voraus fahren, damit Verbrauch, Trend und Bestzeiten da sind
        steps = int(warmup_laps * 125 / 0.25)
        for _ in range(steps):
            self.tick(0.25)

    # -- Zeit laufen lassen --

    def tick(self, dt: float) -> RaceState:
        self.t += dt
        for c in self.cars:
            if c["i"] == PIT_CAR and c["pit_until"] < self.t and c["laps"] % 3 == 2:
                # alle drei Runden ein Stopp: 6 s rein, 14 s stehen, 6 s raus
                frac = c["prog"] - math.floor(c["prog"])
                if frac > 0.97 and c["pit_from"] < self.t - 60:
                    c["pit_from"] = self.t
                    c["pit_until"] = self.t + 26
                    c["stops"] += 1
            standing = c["pit_from"] + 6 <= self.t < c["pit_until"] - 6
            if not standing:
                c["prog"] += dt / c["lap_t"]
            while c["prog"] >= c["laps"] + 1:
                c["laps"] += 1
                lap_time = self.t - c["lap_start"]
                if c["laps"] > 1:
                    c["last"] = lap_time
                    if c["best"] is None or lap_time < c["best"]:
                        c["best"] = lap_time
                c["lap_start"] = self.t
                c["lap_t"] = c["base"] + self.rng.uniform(-0.5, 0.7)
                if c["i"] == PLAYER:
                    self.fuel -= 3.38 + self.rng.uniform(-0.12, 0.12)
                    self.energy -= 0.053 + self.rng.uniform(-0.002, 0.002)
                    self.wear = [w - 0.011 for w in self.wear]
        self.state = self._build()
        self.tracker.update(self.state)
        return self.state

    def _build(self) -> RaceState:
        t = self.t
        if self.kind == SessionKind.RENNEN:
            order = sorted(self.cars, key=lambda c: -c["prog"])
        else:  # Training/Quali: nach Bestzeit
            order = sorted(self.cars, key=lambda c: (c["best"] is None, c["best"] or 0))
        cars: list[CarState] = []
        per_class: dict[str, int] = {}
        me_frac = 0.0
        for pos, c in enumerate(order, 1):
            per_class[c["cls"]] = per_class.get(c["cls"], 0) + 1
            frac = c["prog"] - math.floor(c["prog"])
            in_pit = c["pit_from"] <= t < c["pit_until"]
            pit_state = PitState.KEINER
            if in_pit:
                if t < c["pit_from"] + 6:
                    pit_state = PitState.EINFAHRT
                elif t >= c["pit_until"] - 6:
                    pit_state = PitState.AUSFAHRT
                else:
                    pit_state = PitState.STEHT
            elif c["i"] == REQ_CAR and self.lmu:
                pit_state = PitState.ANGEFORDERT
            player = c["i"] == PLAYER
            if player:
                me_frac = frac
            cars.append(
                CarState(
                    car_id=str(c["i"]),
                    driver=c["drv"],
                    number=c["num"],
                    team="",
                    model=c["model"],
                    brand=c["brand"],
                    car_class=c["cls"],
                    position=pos,
                    class_position=per_class[c["cls"]],
                    laps=max(0, c["laps"]),
                    lap_dist=frac * L,
                    best_lap=c["best"],
                    last_lap=c["last"],
                    est_lap_time=c["base"],
                    time_into_lap=frac * c["base"],
                    in_pits=in_pit,
                    pit_state=pit_state,
                    pit_stops=c["stops"],
                    penalties=1 if c["i"] == PEN_CAR else 0,
                    start_position=c["i"] + 1,
                    energy=max(0.0, (self.energy if player else 0.9 - c["i"] * 0.045))
                    if self.lmu
                    else None,
                    fuel=self.fuel if player else None,
                    fuel_capacity=90.0 if player else None,
                    tyre_compound="Medium" if c["i"] % 4 else "Soft",
                    is_player=player,
                    speed=0.0 if in_pit and pit_state == PitState.STEHT else L / c["base"],
                    blue_flag=player and (t % 40) < 12,
                    sector=1 + min(2, int(frac * 3)) if self.lmu else None,
                    irating=None if self.lmu else 4800 - c["i"] * 230,
                    license="" if self.lmu else ("A 4.12", "B 3.20", "C 2.85")[c["i"] % 3],
                    license_color="" if self.lmu else ("#0153db", "#00c702", "#fedc04")[c["i"] % 3],
                )
            )
        # Gelb: in manchen Momenten steht ein Auto 250 m vor dir
        yellow = (t % 50) > 32
        if yellow:
            for car in cars:
                d = (car.lap_dist - me_frac * L) % L
                if 150 < d < 400 and not car.is_player:
                    car.speed = 3.0
                    break
        return RaceState(
            sim="LMU" if self.lmu else "iRacing",
            wall_time=t,
            session_kind=self.kind,
            session_no=1,
            session_time=1800.0 + t,
            session_end=3 * 3600.0,
            max_laps=None,
            phase=Phase.GRUEN,
            track="Bahrain International Circuit",
            track_length=L,
            air_temp=26.0,
            track_temp=32.0,
            wetness=0.0,
            rain=0.0,
            sector_yellow=yellow,
            humidity=None if self.lmu else 0.56,
            wind_speed=None if self.lmu else 2.2,
            wind_dir=None if self.lmu else 1.6,
            sky=3,
            grip="niedrig",
            incident_limit=None if self.lmu else 17,
            sector_starts=[] if self.lmu else [k / 10 for k in range(10)],
            cars=cars,
            player=self._player(me_frac),
            player_id=str(PLAYER),
        )

    def _player(self, frac: float) -> PlayerState:
        t = self.t
        # Pedale nach Streckenabschnitt: vor Kurven bremsen, danach Gas
        ph = frac * 9 % 1.0
        brake = max(0.0, 1 - ph / 0.12) if ph < 0.12 else 0.0
        throttle = 0.0 if ph < 0.16 else min(1.0, (ph - 0.16) / 0.12)
        steer = math.sin(frac * 9 * 2 * math.pi + 0.6) * 0.35 if ph < 0.4 else 0.03
        speed = 120 + 150 * throttle * (1 - brake)
        me = self.cars[PLAYER]
        # Raddrehzahl (nur LMU): kurz blockiert beim harten Bremsen, Durchdrehen beim Gasgeben
        rot = -(speed / 3.6) / 0.34
        wheels = [rot] * 4
        if 0.25 < brake < 0.55:
            wheels[0] = rot * 0.3
        if 0.35 < throttle < 0.55:
            wheels[3] = rot * 1.35
        temps = []
        for k in range(4):
            base = 84 + (6 if k < 2 else 0) + 4 * math.sin(t / 9 + k)
            temps.append([base + 3, base + 1, base - 2])
        return PlayerState(
            throttle=throttle,
            brake=brake,
            clutch=0.0,
            steering=steer,
            gear=max(1, min(6, int(speed / 45) + 1)),
            speed_kmh=speed,
            # Drehzahl steigt im Gang an und fällt beim Hochschalten (für die Schaltblitze)
            rpm=6400 + 2600 * ((speed / 45) % 1.0),
            rpm_max=9000,
            gear_max=6,
            shift_first=None if self.lmu else 7200.0,
            shift_rpm=None if self.lmu else 8600.0,
            shift_blink=None if self.lmu else 8800.0,
            incidents=None if self.lmu else 2,
            abs_active=0.55 < brake < 0.95,
            tc_active=self.lmu and 0.05 < throttle < 0.6,
            delta_best=0.18 * math.sin(t / 7) - 0.05,
            lap_time_current=t - me["lap_start"],
            energy=self.energy if self.lmu else None,
            fuel=self.fuel,
            fuel_capacity=90.0,
            tyre_wear=list(self.wear),
            tyre_temp=[sum(x) / 3 for x in temps],
            tyre_compound="Medium",
            tyre_temp_ico=temps,
            tyre_inner=[sum(x) / 3 + 6 for x in temps],
            tyre_pressure=[171.0, 172.5, 168.0, 169.5],
            brake_temp=[420 + 160 * brake, 430 + 160 * brake, 360, 365],
            tyre_compound_type=[1, 1, 1, 1],
            track_limits_points=1.5,
            water_temp=88.0,
            oil_temp=104.0,
            brake_bias=54.0,
            input_time=t,
            wheel_rot=wheels if self.lmu else None,
        )
