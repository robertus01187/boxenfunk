"""Aufbereitung für die Anzeigen: welche Zeilen, welche Abstände, welcher Verbrauch.

Ohne Qt, damit es sich mit Aufnahmen testen lässt. Die Overlays zeichnen nur noch.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from boxenfunk.core.tracker import SessionTracker
from boxenfunk.model.race_state import CarState, Phase, PlayerState, RaceState, SessionKind


@dataclass
class StandingsRow:
    car: CarState
    gap: str  # Abstand zum Klassenführenden, "+2L" bei Überrundung
    interval: str  # Abstand zum Auto davor in der Klasse
    gained: int | None
    last_kind: str  # "ob" = Klassenbestzeit, "pb" = eigene Bestzeit, "" sonst
    stint: int
    trend: list[float | None]
    gap_before: bool = False  # Lücke (ausgelassene Plätze) vor dieser Zeile


def gap_between(st: RaceState, car: CarState, ref: CarState) -> str:
    """Abstand von ``car`` hinter ``ref`` (ref liegt vorn), als Text.

    Wie TinyPedal (``calc_time_gap_behind``): Mehr als eine Runde Rückstand → "+1L". Sonst
    Unterschied der vom Spiel geschätzten Zeit seit Start/Ziel; liegt ``car`` auf der Strecke
    scheinbar vorn, eine geschätzte Rundenzeit dazu. Fehlen die Werte: Summe der Abstände zum
    jeweils davor liegenden Auto, so wie das Spiel sie meldet.
    """
    L = st.track_length or 1.0
    behind = (ref.laps + ref.lap_dist / L) - (car.laps + car.lap_dist / L)
    if behind > 1.0:
        return f"+{int(behind)}L"
    if behind < 0:  # schon vorbei, Platz noch nicht umgestellt (TinyPedal zeigt dann 0)
        return "0.0"
    if ref.time_into_lap is not None and car.time_into_lap is not None and car.est_lap_time:
        total = ref.time_into_lap - car.time_into_lap
        if total < 0:
            total += car.est_lap_time
    else:
        total = 0.0
        for c in st.cars[ref.position : car.position]:
            if c.gap_ahead is None:
                return ""
            total += c.gap_ahead
    if total < 0:
        return ""
    return f"{total:.0f}" if total >= 100 else f"{total:.1f}"


def best_lap_gap(car: CarState, ref: CarState) -> str:
    """Training/Quali: Rückstand der Bestzeit auf ``ref`` (Rundenzahlen sind dort egal)."""
    if car.best_lap is None or ref.best_lap is None:
        return "–"
    d = car.best_lap - ref.best_lap
    return f"{d:.3f}" if d < 10 else f"{d:.1f}"


def live_order(cars: list[CarState], track_length: float) -> list[CarState]:
    """Klasse nach Lage auf der Strecke („Live-Positionen“, wie im Standings-Muster).

    Das Spiel stellt die Plätze erst an Messpunkten um (LMU an Start/Ziel und den Sektoren).
    Hier tauschen zwei Autos, die in der Wertung direkt hintereinander liegen, sofort, wenn das
    hintere auf der Strecke schon vorbei ist (weniger als eine halbe Runde Unterschied).
    Autos in der Garage oder stehend in der Box, im Ziel, ausgeschieden oder noch ohne erste Runde bleiben, wo das Spiel
    sie einordnet. Die Klassenplätze werden neu gezählt (als Kopie, das Spiel-Ergebnis bleibt).
    """
    L = track_length or 0.0
    if L <= 0:
        return cars

    def dist(c: CarState) -> float:
        return c.laps + min(max(c.lap_dist, 0.0), L) / L

    def movable(c: CarState) -> bool:
        parked = c.in_garage or (c.in_pits and c.speed < 1.0)
        return c.laps >= 1 and not (c.finished or c.dnf or parked)

    out = list(cars)
    for _ in range(len(out)):
        swapped = False
        for i in range(1, len(out)):
            a, b = out[i - 1], out[i]
            if movable(a) and movable(b) and 0 < dist(b) - dist(a) < 0.5:
                out[i - 1], out[i] = b, a
                swapped = True
        if not swapped:
            break
    return [
        c if c.class_position == i else replace(c, class_position=i) for i, c in enumerate(out, 1)
    ]


def standings_blocks(
    st: RaceState,
    tr: SessionTracker,
    top: int = 3,
    around: int = 2,
    other_top: int = 3,
    only_my_class: bool = False,
    live: bool = False,
) -> list[tuple[str, list[StandingsRow]]]:
    """Je Klasse ein Block: Spitze + Autos um mich (eigene Klasse) bzw. nur Spitze (andere).

    ``only_my_class``: nur den Block der eigenen Klasse. Im Rennen zählen Abstände auf der
    Strecke, in Training und Quali der Rückstand der Bestzeit. ``live``: im Rennen nach
    der Lage auf der Strecke sortieren statt nach dem letzten Messpunkt (``live_order``).
    """
    me = st.player_car()
    race = st.session_kind == SessionKind.RENNEN
    gap_fn = gap_between if race else (lambda _st, c, ref: best_lap_gap(c, ref))
    blocks = []
    for cls in st.classes():
        if only_my_class and me is not None and cls != me.car_class:
            continue
        cars = [c for c in st.cars if c.car_class == cls]
        if live and race and st.phase in (Phase.GRUEN, Phase.GELB):
            cars = live_order(cars, st.track_length)
        if me is not None and cls == me.car_class:
            idx = next(i for i, c in enumerate(cars) if c.car_id == me.car_id)
            keep = set(range(min(top, len(cars))))
            lo = max(0, idx - around)
            hi = min(len(cars), idx + around + 1)
            # Am Ende der Klasse trotzdem gleich viele Zeilen zeigen
            while hi - lo < 2 * around + 1 and (lo > 0 or hi < len(cars)):
                if lo > 0:
                    lo -= 1
                else:
                    hi += 1
            keep |= set(range(lo, hi))
        else:
            if other_top <= 0:
                continue
            keep = set(range(min(other_top, len(cars))))
        rows: list[StandingsRow] = []
        prev = -1
        for i in sorted(keep):
            c = cars[i]
            leader = cars[0]
            ahead = cars[i - 1] if i > 0 else None
            if c.last_lap and c.last_lap == tr.best_lap_class.get(cls):
                kind = "ob"
            elif c.laps >= 2 and c.last_lap and c.best_lap and c.last_lap == c.best_lap:
                kind = "pb"
            else:
                kind = ""
            rows.append(
                StandingsRow(
                    car=c,
                    gap="" if i == 0 else gap_fn(st, c, leader),
                    interval="" if ahead is None else gap_fn(st, c, ahead),
                    gained=tr.positions_gained(c),
                    last_kind=kind,
                    stint=tr.stint_laps(c),
                    trend=[]
                    if c.is_player or (me and c.car_class != me.car_class)
                    else tr.trend(st, c),
                    gap_before=prev >= 0 and i != prev + 1,
                )
            )
            prev = i
        blocks.append((cls, rows))
    return blocks


@dataclass
class EnergyView:
    kind: str  # "energy" (VE, Anteil) oder "fuel" (Liter)
    level: float  # VE 0–1 bzw. Liter
    capacity: float | None
    avg_per_lap: float | None  # Ø der letzten 5 sauberen Runden (Zusatzanzeige)
    last_lap: float | None  # Verbrauch der letzten Runde
    laps_left: float | None
    target_laps: int | None  # Ziel = eine Runde mehr als jetzt möglich
    allowed_per_lap: float | None
    save_per_lap: float | None  # positiv = so viel pro Runde sparen
    est_per_lap: float | None = None  # Schätzung dieser Runde (TinyPedal)
    race_laps_left: float | None = None  # Runden bis zum Ende ab jetzt (Bruchteil)
    need_end: float | None = None  # so viel jetzt nachtanken, um ins Ziel zu kommen
    need_end_safe: float | None = None  # dasselbe mit Sicherheitsrunden
    stops_needed: int | None = None  # Stopps, wenn eine Füllung nicht reicht


def race_laps_left(st: RaceState, tr: SessionTracker) -> float | None:
    """Runden bis zum Ende ab der jetzigen Position (TinyPedal ``module_fuel``).

    Rundenrennen: Gesamtrunden − gefahrene Runden − Anteil der laufenden Runde.
    Zeitrennen: Restzeit / Rundenzeit + Anteil, aufgerundet auf ganze Runden über die Linie,
    minus Anteil (nach Ablauf der Zeit wird die Runde noch zu Ende gefahren).
    Rundenzeit („Pace“): Schnitt der letzten 3 gültigen eigenen Runden, sonst Bestzeit oder die
    vom Spiel geschätzte Rundenzeit.
    """
    me = st.player_car()
    if me is None or st.track_length <= 0:
        return None
    lap_into = max(0.0, min(1.0, me.lap_dist / st.track_length))
    if st.max_laps:
        return max(0.0, st.max_laps - me.laps - lap_into)
    left = st.time_remaining
    if left is None:
        return None
    laps = [x for x in tr.recent_laps(me.car_id, 3) if x and x > 0]
    pace = sum(laps) / len(laps) if laps else (me.best_lap or me.est_lap_time)
    if not pace or pace <= 0:
        return None
    end_laps = left / pace + lap_into if left > 0 else lap_into
    return max(0.0, math.ceil(end_laps) - lap_into)


def energy_view(
    st: RaceState,
    tr: SessionTracker,
    kind: str,
    avg_laps: int = 5,
    safety_laps: int = 1,
    plus: int = 1,
) -> EnergyView | None:
    """VE- bzw. Sprit-Anzeige. Rechenweg wie TinyPedal (``module_fuel`` und
    ``widget/fuel_energy_saver``): Schätzung = letzte gültige Runde + Abweichung in dieser Runde,
    Ziel = ``plus`` Runden mehr ab dem Stand zu Beginn dieser Runde. Solange es noch keine gültige
    Runde gibt, gilt der Ø der letzten sauberen Runden."""
    p = st.player
    if p is None:
        me = st.player_car() if st.spectating else None
        if me is None or kind != "energy":
            return None  # beim Zuschauen kein Sprit (LMU liefert ihn dann nicht)
        p = PlayerState(energy=me.energy)
    level = p.energy if kind == "energy" else p.fuel
    if level is None or (kind == "energy" and level <= 0 and not tr.player.laps):
        return None
    cap = 1.0 if kind == "energy" else p.fuel_capacity
    avg = tr.usage_average(kind, avg_laps)
    cons = tr.consumption[kind]
    est = cons.estimate
    last = cons.used_last_raw if cons.used_last_raw else tr.last_usage(kind)
    used_now = cons.used_curr
    if est is None or est <= 0 or (st.spectating and avg):
        # Beim Zuschauen kommt VE nur in Schritten von 0,4 %: der Schnitt glättet das
        est, used_now = avg, 0.0
    laps_left = level / est if est else None
    target = allowed = save = None
    if est:
        at_lap_start = level + used_now
        target = int(round(at_lap_start / est, 1)) + max(1, plus)
        allowed = at_lap_start / target
        save = est - allowed
    # Nachtanken bis zum Ende (TinyPedal: benötigt = Runden bis Ende × Verbrauch − Stand)
    race_left = race_laps_left(st, tr)
    need = need_safe = None
    stops = None
    if race_left is not None and est:
        need = max(0.0, race_left * est - level)
        need_safe = max(0.0, (race_left + safety_laps) * est - level)
        if cap:
            # TinyPedal ``end_stint_pit_counts``: Stopps = Bedarf / (Tank − Rest am Stint-Ende)
            amount_end = level - math.floor(level / est) * est
            per_stop = cap - amount_end
            stops = math.ceil(need_safe / per_stop) if need_safe > 0 and per_stop > 0 else 0
    return EnergyView(
        kind,
        level,
        cap,
        avg,
        last,
        laps_left,
        target,
        allowed,
        save,
        est,
        race_left,
        need,
        need_safe,
        stops,
    )


# --- Sprit-Rechner -------------------------------------------------------------


@dataclass
class FuelCalcRow:
    label: str  # "Ø", "QUALI", "LAST", "-1 LAP"
    per_lap: float | None  # Verbrauch pro Runde (Liter)
    laps_remain: float | None  # so viele Runden reicht der Tank jetzt
    refuel: float | None  # so viel nachtanken, um ins Ziel zu kommen
    fuel_at_end: float | None  # Rest im Ziel, wenn man die BOX-Menge tankt (negativ = fehlt)
    show_per_lap: bool = True  # bei "-1 LAP" nur Nachtanken und Rest


@dataclass
class FuelCalcView:
    level: float  # Liter im Tank
    capacity: float | None
    laps_done: int
    laps_total: float | None  # ≈ Runden im ganzen Rennen
    need_finish: float | None  # Liter, die man ab jetzt bis ins Ziel braucht (Ø)
    rows: list[FuelCalcRow]
    box: float | None  # Menge für den nächsten Stopp (Ø, auf ganze Liter aufgerundet)
    fits: bool  # passt die BOX-Menge in einen Stopp (Tank groß genug)?


def _quali_usage(tr: SessionTracker) -> float | None:
    """Verbrauch der schnellsten sauberen Runde (volles Tempo wie im Qualifying)."""
    laps = [
        lap
        for lap in tr.player.laps
        if not lap.pit and lap.fuel and lap.fuel > 0 and lap.lap_time and lap.lap_time > 0
    ]
    if not laps:
        return None
    return min(laps, key=lambda lap: lap.lap_time).fuel


def fuel_calc_view(
    st: RaceState, tr: SessionTracker, avg_laps: int = 5, reserve_laps: float = 0.0
) -> FuelCalcView | None:
    """Sprit-Rechner nach Roberts Vorlage. Rechenweg wie TinyPedal ``module_fuel``:
    Nachtanken = Runden bis zum Ende × Verbrauch − Tankinhalt; Runden Rest = Tank / Verbrauch.
    Je Zeile ein anderer Verbrauch: Ø der letzten Runden, schnellste Runde, letzte Runde und
    Ø mit einer Runde weniger. „Fuel at end“ = Rest im Ziel, wenn man die BOX-Menge tankt.
    ``reserve_laps``: so viele Runden Sprit (Ø) kommen als Sicherheit auf die BOX-Menge."""
    p = st.player
    me = st.player_car()
    if p is None or p.fuel is None or me is None:
        return None
    level = p.fuel
    cap = p.fuel_capacity
    race_left = race_laps_left(st, tr)
    avg = tr.usage_average("fuel", avg_laps)
    last = tr.consumption["fuel"].used_last_raw or tr.last_usage("fuel")
    quali = _quali_usage(tr)
    base = avg or last

    def need(per: float | None, laps: float | None) -> float | None:
        if not per or laps is None:
            return None
        return laps * per - level

    box = None
    need_base = need(base, race_left)
    if need_base is not None:
        extra = max(0.0, reserve_laps) * (base or 0.0)
        box = float(math.ceil(max(0.0, need_base + extra) - 1e-9))
    rows = []
    for label, per, laps, show in (
        ("Ø", avg, race_left, True),
        ("QUALI", quali, race_left, True),
        ("LAST", last, race_left, True),
        ("-1 LAP", base, None if race_left is None else max(0.0, race_left - 1), False),
    ):
        n = need(per, laps)
        refuel = None if n is None else max(0.0, n)
        end = None if n is None or box is None else box - n
        rows.append(
            FuelCalcRow(label, per, level / per if per else None, refuel, end, show_per_lap=show)
        )
    lap_into = max(0.0, min(1.0, me.lap_dist / st.track_length)) if st.track_length > 0 else 0.0
    total = me.laps + lap_into + race_left if race_left is not None else None
    fits = box is None or cap is None or box <= cap
    return FuelCalcView(
        level,
        cap,
        me.laps,
        total,
        None if need_base is None else need_base + level,
        rows,
        box,
        fits,
    )
