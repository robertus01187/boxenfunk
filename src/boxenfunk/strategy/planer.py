"""Strategie-Rechner: Boxenfenster, Stopps bis ins Ziel und Plan der restlichen Stints.

Rechenweg (SIMRACING_OVERLAY_PROJEKT.md, Abschnitt 6, und TinyPedal ``module_fuel``, GPLv3):

- Verbrauch = Schnitt der letzten sauberen Runden. In LMU zählt, was zuerst leer ist (VE oder
  Sprit), in iRacing der Sprit.
- Späteste Runde: die letzte, die mit ``RESERVE`` Runden Sicherheit noch zu schaffen ist.
- Früheste Runde: so früh, dass danach trotzdem kein zusätzlicher Stopp nötig wird.
- Restliche Runden: Restzeit minus die Zeit, die die Stopps selbst kosten, geteilt durch dein
  Tempo, plus die Runde, die nach Ablauf der Zeit noch zu Ende gefahren wird.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from boxenfunk.core.pitloss import (
    DRIVER_TIME,
    DoomSettings,
    DoomView,
    PitLoss,
    doom_view,
    stop_time,
)
from boxenfunk.core.tracker import SessionTracker
from boxenfunk.core.views import energy_view
from boxenfunk.model.race_state import Phase, RaceState, SessionKind
from boxenfunk.strategy.stints import StintLog

RESERVE = 0.3  # Runden Sicherheit (Standard)
MAX_STOPS = 60
SAVE_LIMIT = 0.08  # mehr als 8 % sparen ist kein realistischer Vorschlag


@dataclass
class PlanSettings:
    double: bool = True  # Fahrer bleibt für zwei Stints drin
    detect: bool = True  # Fahrerwechsel automatisch erkennen
    tyres_below: float = 0.5  # neue Reifen, wenn sie den nächsten Stint darunter beenden würden
    neighbours: int = 1
    reserve: float = RESERVE  # so viele Runden Sicherheit bleiben im Tank


@dataclass
class Segment:
    t0: float
    t1: float
    driver: str
    kind: str  # "done" | "now" | "plan"


@dataclass
class DriverRow:
    name: str
    seconds: float
    driving: bool


@dataclass
class StrategyView:
    now: float
    total: float  # Ende der Zeitleiste in Sekunden
    segments: list[Segment]
    drivers: list[DriverRow]
    per_lap: float  # Verbrauch pro Runde als Anteil einer vollen Füllung
    kind: str  # "energy" | "fuel": was zuerst leer ist
    laps_end: float  # Runden bis ins Ziel (ab jetzt)
    stops: int
    # Nächster Stopp (None = keiner mehr nötig)
    window: tuple[int, int] | None = None  # früheste/späteste Runde, in der du reinkommst
    window_t: tuple[float, float] | None = None
    laps_to: int = 0  # Runden bis zur spätesten
    time_to: float = 0.0
    stand: float = 0.0
    stand_menu: bool = False
    fill: float = 1.0  # Anteil nach dem Tanken (1 = voll)
    fill_amount: float | None = None  # Liter, wenn Sprit
    tyres: bool | None = None  # None = nicht bekannt
    next_driver: str = ""
    driver_change: bool = False
    rejoin: DoomView | None = None
    yellow: bool = False
    save_per_lap: float | None = None  # so viel pro Runde sparen = ein Stopp weniger
    lap: int = 0


def _limits(st: RaceState, tr: SessionTracker) -> tuple[str, float, float, float] | None:
    """(Art, Runden jetzt im Tank, Runden pro voller Füllung, Verbrauch als Anteil).

    Bei VE und Sprit zählt, was früher leer ist, und zwar getrennt für jetzt und für eine volle
    Füllung: GT3 tanken in LMU oft nur so viel Sprit, wie zur VE passt, der Tank fasst mehr."""
    found = []
    for kind in ("energy", "fuel"):
        v = energy_view(st, tr, kind)
        if v is None or not v.capacity:
            continue
        per = v.avg_per_lap or v.est_per_lap
        if not per or per <= 0:
            continue
        found.append((v.capacity / per, kind, v.level / per, per / v.capacity))
    if not found:
        return None
    full, kind, _, share = min(found)
    return kind, min(f[2] for f in found), full, share


def _pace(st: RaceState, tr: SessionTracker, pl: PitLoss) -> float | None:
    me = st.player_car()
    laps = [x for x in tr.recent_laps(me.car_id, 5) if x and x > 0]
    if laps:
        s = sorted(laps)
        return s[(len(s) - 1) // 2]  # Mitte: eine Runde mit Boxenstopp verfälscht nichts
    return pl.ref.pace or me.best_lap or me.est_lap_time


def _count_stops(rest: float, first: float, per_tank: float) -> int:
    """Nötige Stopps für ``rest`` Runden, wenn der Tank noch ``first`` Runden reicht."""
    if rest <= first:
        return 0
    return min(MAX_STOPS, math.ceil((rest - first) / max(1.0, per_tank) - 1e-9))


def laps_and_stops(
    st: RaceState, pace: float, frac: float, first: int, per_tank: int, loss: float
) -> tuple[int, int] | None:
    """(Zieldurchfahrten bis zum Ende, Stopps). Jeder Stopp kostet Rennzeit und damit Runden."""
    me = st.player_car()
    if st.max_laps:
        laps = max(0, st.max_laps - me.laps)
        return laps, _count_stops(laps, first, per_tank)
    left = st.time_remaining
    if left is None:
        return None
    laps = 0
    for stops in range(MAX_STOPS):
        t = max(0.0, left - stops * loss)
        laps = math.ceil(t / pace + frac - 1e-6) if left > 0 else 1
        if _count_stops(laps, first, per_tank) <= stops:
            return laps, stops
    return laps, MAX_STOPS


def _tyres_needed(st: RaceState, log: StintLog, below: float, next_laps: float) -> bool | None:
    """Neue Reifen beim nächsten Stopp? Hochgerechnet aus der Abnutzung in diesem Stint."""
    p = st.player
    me = st.player_car()
    if p is None or me is None:
        return None
    if p.pit_menu_tyres is not None:
        return p.pit_menu_tyres
    if len(p.tyre_wear) != 4:
        return None
    worst = min(p.tyre_wear)
    cur = log.current
    if cur is None or cur.wear0 is None or me.laps - cur.lap0 < 3:
        return None  # noch zu wenig gefahren
    per_lap = max(0.0, cur.wear0 - worst) / (me.laps - cur.lap0)
    return worst - per_lap * next_laps < below


def _order(log: StintLog, now: float, n: int, double: bool) -> list[str]:
    """Fahrer der nächsten ``n`` Stints: wer am wenigsten gefahren ist, kommt als Nächster."""
    names = log.drivers()
    if not names or not log.stints:
        return [""] * n
    cur = log.stints[-1].driver
    row = log.in_a_row()
    time_of = {d: log.drive_time(d, now) for d in names}
    done = [s.t1 - s.t0 for s in log.stints if s.t1 is not None and s.known]
    typical = sorted(done)[len(done) // 2] if done else 3000.0
    out = []
    for _ in range(n):
        if len(names) > 1 and not (double and row < 2):
            others = [d for d in names if d != cur]
            nxt = min(others, key=lambda d: (time_of[d], names.index(d)))
        else:
            nxt = cur
        row = row + 1 if nxt == cur else 1
        cur = nxt
        time_of[cur] = time_of.get(cur, 0.0) + typical
        out.append(cur)
    return out


def strategy_view(
    st: RaceState,
    tr: SessionTracker,
    log: StintLog,
    pl: PitLoss,
    cfg: PlanSettings,
    game: str = "lmu",
) -> StrategyView | None:
    me = st.player_car()
    if me is None or st.track_length <= 0 or st.session_kind != SessionKind.RENNEN:
        return None
    lim = _limits(st, tr)
    pace = _pace(st, tr, pl)
    if lim is None or not pace or pace <= 0:
        return None
    kind, laps_now, laps_full, per_lap = lim
    now = st.session_time
    frac = min(max(me.lap_dist / st.track_length, 0.0), 1.0)
    # In Zieldurchfahrten gerechnet: so oft komme ich noch über die Linie bzw. an die Box
    first = max(0, math.floor(laps_now + frac - cfg.reserve))
    per_tank = max(1, math.floor(laps_full - cfg.reserve))

    view = energy_view(st, tr, kind)
    base = DoomSettings(fill="voll", tyres=False)
    stand, menu = stop_time(st, pl, base, view, game)
    full_stand = pl.full_tank(st.track)
    pass_t, _ = pl.pass_time(st.track)
    res = laps_and_stops(st, pace, frac, first, per_tank, pass_t + full_stand)
    if res is None:
        return None
    laps, stops = res

    def at_line(n: int) -> float:
        """Zeit, zu der ich das ``n``-te Mal über die Linie komme (ohne Stopps)."""
        return now + max(0.0, n - frac) * pace

    # Fahrer
    names = log.drivers() if cfg.detect else []
    order = _order(log, now, stops, cfg.double) if cfg.detect else [""] * stops
    cur = log.current
    segs = [
        Segment(s.t0, s.t1, s.driver if cfg.detect else "", "done")
        for s in log.stints
        if s.t1 is not None
    ]
    start = cur.t0 if cur is not None else (segs[-1].t1 if segs else 0.0)
    driver = (cur.driver if cur is not None else me.driver) if cfg.detect else ""

    out = StrategyView(
        now=now,
        total=0.0,
        segments=segs,
        drivers=[
            DriverRow(d, log.drive_time(d, now), d == driver and cur is not None) for d in names
        ],
        per_lap=per_lap,
        kind=kind,
        laps_end=laps - frac,
        stops=stops,
        yellow=st.phase == Phase.GELB,
        lap=me.laps,
    )
    if stops == 0:
        end = at_line(laps)
        segs.append(Segment(start, end, driver, "now"))
        out.total = max(end, st.session_end or 0.0)
        return out

    # Gezählt wird die Runde, an deren Ende du reinkommst: 1 = am Ende der laufenden
    latest = max(1, min(first, laps - 1))
    earliest = min(latest, max(1, laps - stops * per_tank))
    out.window = (me.laps + earliest, me.laps + latest)
    out.window_t = (at_line(earliest), at_line(latest))
    out.laps_to = latest
    out.time_to = max(0.0, at_line(latest) - now)
    # Wie voll? Beim letzten Stopp nur so viel, wie bis ins Ziel nötig ist
    after = laps - latest
    need = min(1.0, (after + cfg.reserve) * per_lap)
    out.fill = need if stops == 1 else 1.0
    level_then = max(0.0, (laps_now - (latest - frac)) * per_lap)
    out.next_driver = order[0]
    out.driver_change = bool(order[0]) and order[0] != driver
    next_laps = latest - frac + min(after, per_tank)
    out.tyres = _tyres_needed(st, log, cfg.tyres_below, next_laps)
    if menu:
        out.stand = stand
    else:
        out.stand = service_time(
            max(0.0, out.fill - level_then) * full_stand,
            pl.tyre_time(st.track, game) if out.tyres else 0.0,
            out.driver_change,
            game,
        )
    out.stand_menu = menu
    if kind == "fuel" and view is not None and view.capacity:
        out.fill_amount = max(0.0, out.fill - level_then) * view.capacity
    # Plan der restlichen Stints
    t = at_line(latest)
    segs.append(Segment(start, t, driver, "now"))
    left = after
    for i in range(stops):
        t0 = t + pass_t + (out.stand if i == 0 else full_stand)
        n = left if i == stops - 1 else min(left, per_tank)
        t = t0 + n * pace
        left -= n
        segs.append(Segment(t0, t, order[i], "plan"))
    out.total = max(t, st.session_end or 0.0)
    # Spar-Ziel (W-02): mit einem Stopp weniger ins Ziel
    usable = laps_now * per_lap + (stops - 1) - cfg.reserve * per_lap
    if laps - frac > 0:
        save = per_lap - usable / (laps - frac)
        if 0 < save <= SAVE_LIMIT * per_lap:
            out.save_per_lap = save
    if not out.yellow:
        doom = DoomSettings(
            custom=pass_t + out.stand, neighbours=cfg.neighbours, other_classes="aus"
        )
        out.rejoin = doom_view(st, pl, doom, view, game)
    return out


def service_time(fuel_t: float, tyre_t: float, driver_change: bool, game: str) -> float:
    """Standzeit aus den Einzelteilen. 8h Bahrain (LMU, GT3, 15.11.2026): Nur Auffüllen 39–41 s,
    mit Fahrerwechsel 51–52 s, mit Fahrerwechsel und Reifen ebenfalls 51,8 s. Reifen laufen also
    neben dem Fahrerwechsel mit."""
    swap = DRIVER_TIME if driver_change else 0.0
    return fuel_t + max(tyre_t, swap)
