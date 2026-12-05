"""Circle of Doom: Wo komme ich raus, wenn ich jetzt an die Box fahre?

Vorbild TinyPedal (GPLv3, github.com/TinyPedal/TinyPedal):

- ``widget/track_map.py`` (``draw_pitout_prediction``): Die Stelle, an der man nach dem Stopp
  wieder auf der Strecke ist, wird über die Zeit auf der eigenen Vergleichsrunde gesucht
  (``deltaBestData`` = Meter → Sekunden, auf das aktuelle Tempo skaliert). Genauso hier:
  „Geist“ = die Stelle, an der ich auf meiner Vergleichsrunde *Boxenverlust* Sekunden früher war.
- ``module/module_mapping.py``: Ein- und Ausfahrt der Boxengasse werden bei jedem eigenen
  Boxenbesuch gelernt. Boxenfunk misst zusätzlich gleich die ganze Durchfahrt: Zeit in der
  Boxengasse − Standzeit − Zeit, die dieselbe Strecke auf der Vergleichsrunde dauert.
- ``widget/pit_stop_estimate.py`` / ``adapter/lmu_restapi.py``: Standzeit in LMU aus dem
  Boxenmenü des Spiels (``/rest/strategy/pitstop-estimate`` → ``total``).

Boxenverlust = Durchfahrt (gelernt, sonst Startwert) + Standzeit (Boxenmenü oder geschätzt aus
Tankmenge, Reifen- und Fahrerwechsel). Gelernte Werte gelten je Strecke und werden gespeichert.
"""

from __future__ import annotations

import math
from bisect import bisect_left
from dataclasses import dataclass, field

from boxenfunk.model.race_state import CarState, RaceState

# Startwerte, bis Boxenfunk sie bei deinen eigenen Stopps gelernt hat
DEFAULT_PASS = 25.0  # s Durchfahrt der Boxengasse (ohne Stehen) gegenüber einer normalen Runde
FULL_TANK = 40.0  # s für einen ganzen Tank (bzw. 100 % VE)
TYRE_TIME = {"lmu": 12.0, "iracing": 6.0}  # s für vier Reifen
DRIVER_TIME = 10.0  # s Fahrerwechsel
UNCERTAINTY = (5.0, 3.0)  # ± s: ungelernt, gelernt
KEEP = 5  # so viele gelernte Stopps je Strecke merken


def interp(xs: list[float], ys: list[float], x: float) -> float:
    i = bisect_left(xs, x)
    if i <= 0:
        return ys[0]
    if i >= len(xs):
        return ys[-1]
    x0, x1 = xs[i - 1], xs[i]
    if x1 <= x0:
        return ys[i]
    return ys[i - 1] + (ys[i] - ys[i - 1]) * (x - x0) / (x1 - x0)


class RefLap:
    """Eigene Vergleichsrunde: Meter seit Start/Ziel → Sekunden seit Start/Ziel.

    Wie TinyPedal die beste saubere Runde, auf das Tempo der letzten Runden skaliert."""

    def __init__(self) -> None:
        self.dist: list[float] = []
        self.time: list[float] = []
        self.best: float | None = None
        self.recent: list[float] = []
        self._cur: list[tuple[float, float]] = []
        self._start: float | None = None
        self._prev: float | None = None
        self._dirty = True

    @property
    def pace(self) -> float | None:
        if not self.recent:
            return self.best
        r = sorted(self.recent[-3:])
        return r[len(r) // 2]

    def update(self, me: CarState, t: float, track_len: float) -> None:
        d = me.lap_dist
        prev, self._prev = self._prev, d
        if prev is not None and prev > track_len * 0.8 and d < track_len * 0.2:
            # Über Start/Ziel (am Sprung der Strecke erkannt, nicht am Rundenzähler: iRacing
            # zählt die Runde schon etwas vor der Linie)
            cross = t - d / me.speed if me.speed > 5 else t
            if self._start is not None and not self._dirty and len(self._cur) > 20:
                lap_t = cross - self._start
                if me.last_lap and abs(me.last_lap - lap_t) < 1.0:
                    lap_t = me.last_lap  # Zeit vom Spiel ist genauer
                if 20.0 < lap_t < 1200.0 and self._cur[-1][0] > track_len * 0.9:
                    self._finish(lap_t, track_len)
            self._start = cross
            self._cur = []
            self._dirty = me.in_pits
        if self._start is None:
            return
        if me.in_pits or me.in_garage:
            self._dirty = True
        if self._cur and d < self._cur[-1][0] - 50:
            self._dirty = True  # zurückgesetzt
        if not self._cur or d > self._cur[-1][0] + 5:
            self._cur.append((d, t - self._start))

    def _finish(self, lap_t: float, track_len: float) -> None:
        if self.best is not None and lap_t > self.best * 1.25:
            return  # langsame Runde (Gelb, Fehler): nicht fürs Tempo
        self.recent.append(lap_t)
        del self.recent[:-5]
        if self.best is None or lap_t < self.best:
            self.best = lap_t
            pts = [(0.0, 0.0), *self._cur, (track_len, lap_t)]
            self.dist = [d for d, _ in pts]
            self.time = [x for _, x in pts]

    def ready(self) -> bool:
        return len(self.dist) > 3 and bool(self.best)

    def time_at(self, d: float, lap_t: float, track_len: float) -> float:
        """Sekunden seit Start/Ziel an der Stelle ``d`` (Runde dauert ``lap_t``)."""
        if self.ready():
            return interp(self.dist, self.time, d) * lap_t / self.best
        return d / track_len * lap_t

    def dist_at(self, t: float, lap_t: float, track_len: float) -> float:
        """Stelle (Meter), an der man ``t`` Sekunden nach Start/Ziel ist."""
        if self.ready():
            return interp(self.time, self.dist, t * self.best / lap_t)
        return t / lap_t * track_len


@dataclass
class _Stop:
    t_in: float
    d_in: float
    amount_in: float | None
    wear_in: float | None
    driver: str
    t_last: float
    standstill: float = 0.0
    garage: bool = False


@dataclass
class Learned:
    passes: list[float] = field(default_factory=list)  # Durchfahrt je Stopp (s)
    full_tank: list[float] = field(default_factory=list)  # s für 100 % Tank
    tyres: list[float] = field(default_factory=list)  # s für vier Reifen

    def to_cfg(self) -> dict:
        return {"durchfahrt": self.passes, "volltank": self.full_tank, "reifen": self.tyres}

    @staticmethod
    def from_cfg(d: dict) -> Learned:
        def nums(k: str) -> list[float]:
            v = d.get(k) if isinstance(d, dict) else None
            return [float(x) for x in v if isinstance(x, int | float)][-KEEP:] if v else []

        return Learned(nums("durchfahrt"), nums("volltank"), nums("reifen"))


def _median(v: list[float]) -> float | None:
    if not v:
        return None
    s = sorted(v)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def _amount(st: RaceState) -> tuple[float | None, str]:
    """Tankinhalt als Anteil 0–1: VE, wenn das Auto welche hat, sonst Sprit."""
    p = st.player
    if p is None:
        return None, ""
    if p.energy is not None and p.energy > 0:
        return p.energy, "energy"
    if p.fuel is not None and p.fuel_capacity:
        return p.fuel / p.fuel_capacity, "fuel"
    return None, ""


def _wear(st: RaceState) -> float | None:
    w = st.player.tyre_wear if st.player else None
    return sum(w) / len(w) if w else None


class PitLoss:
    """Lernt bei jedem eigenen Boxenstopp, wie viel Zeit Durchfahrt, Tanken und Reifen kosten."""

    def __init__(self, saved: dict | None = None) -> None:
        self.tracks: dict[str, Learned] = {
            k: Learned.from_cfg(v) for k, v in (saved or {}).items() if isinstance(v, dict)
        }
        self.ref = RefLap()
        self.changed = False  # etwas Neues gelernt (zum Speichern)
        self._stop: _Stop | None = None
        self._was_in: bool | None = None
        self._track = ""
        self._session: tuple | None = None
        self.last_stop: dict | None = None  # zuletzt gemessener Stopp (für Anzeige/Tests)

    def to_cfg(self) -> dict:
        return {k: v.to_cfg() for k, v in self.tracks.items()}

    def learned(self, track: str) -> Learned:
        return self.tracks.setdefault(track, Learned())

    def update(self, st: RaceState | None) -> None:
        if st is None or st.track_length <= 0 or st.spectating or st.replay:
            self._stop = None
            self._was_in = None
            return
        me = st.player_car()
        if me is None or st.player is None:
            self._stop = None
            self._was_in = None
            return
        key = (st.track, st.session_kind, st.session_no, me.car_id)
        if key != self._session:
            self._session = key
            self.ref = RefLap()
            self._stop = None
            self._was_in = None
        self._track = st.track
        t = st.session_time
        self.ref.update(me, t, st.track_length)
        was = self._was_in
        self._was_in = me.in_pits
        if was is None:
            return
        if not was and me.in_pits and not me.in_garage:
            amount, _ = _amount(st)
            self._stop = _Stop(t, me.lap_dist, amount, _wear(st), me.driver, t)
            return
        s = self._stop
        if s is None:
            return
        if me.in_pits:
            dt = t - s.t_last
            if me.speed < 0.5 and 0 < dt < 5:
                s.standstill += dt
            s.t_last = t
            s.garage |= me.in_garage
            return
        # Wieder draußen: auswerten
        self._stop = None
        if s.garage:
            return
        self._learn(st, me, s, t)

    def _learn(self, st: RaceState, me: CarState, s: _Stop, t: float) -> None:
        L = st.track_length
        lap_t = self.ref.pace or me.est_lap_time or me.best_lap
        if not lap_t or not self.ref.ready():
            return  # ohne saubere Vergleichsrunde lässt sich die Durchfahrt nicht messen
        lane = t - s.t_in
        if not 0 < lane < 900:
            return
        a = self.ref.time_at(s.d_in, lap_t, L)
        b = self.ref.time_at(me.lap_dist, lap_t, L)
        normal = (b - a) % lap_t
        loss = lane - s.standstill - normal
        rec = {"durchfahrt": loss, "standzeit": s.standstill, "boxengasse": lane}
        lrn = self.learned(st.track)
        if 3.0 < loss < 120.0:
            lrn.passes = [*lrn.passes, round(loss, 2)][-KEEP:]
            self.changed = True
        amount, _ = _amount(st)
        wear = _wear(st)
        tyres = wear is not None and s.wear_in is not None and wear > s.wear_in + 0.02
        driver = me.driver != s.driver
        added = amount - s.amount_in if amount is not None and s.amount_in is not None else 0.0
        rec.update(getankt=added, reifen=tyres, fahrer=driver)
        if not driver and s.standstill > 2:
            if not tyres and added > 0.1:
                lrn.full_tank = [*lrn.full_tank, round(s.standstill / added, 2)][-KEEP:]
                self.changed = True
            elif tyres:
                fuel_t = max(0.0, added) * (_median(lrn.full_tank) or FULL_TANK)
                tyre_t = s.standstill - fuel_t
                if 2.0 < tyre_t < 60.0:
                    lrn.tyres = [*lrn.tyres, round(tyre_t, 2)][-KEEP:]
                    self.changed = True
        self.last_stop = rec

    # -- Werte für die Rechnung --

    def pass_time(self, track: str) -> tuple[float, bool]:
        """(Durchfahrt in s, gelernt?)"""
        v = _median(self.tracks[track].passes) if track in self.tracks else None
        return (v, True) if v is not None else (DEFAULT_PASS, False)

    def full_tank(self, track: str) -> float:
        v = _median(self.tracks[track].full_tank) if track in self.tracks else None
        return v or FULL_TANK

    def tyre_time(self, track: str, game: str) -> float:
        v = _median(self.tracks[track].tyres) if track in self.tracks else None
        return v or TYRE_TIME.get(game, TYRE_TIME["lmu"])


@dataclass
class Dot:
    frac: float  # Stelle auf der Runde 0–1
    color_class: str
    same_class: bool
    in_pits: bool


@dataclass
class Row:
    number: str
    name: str
    car_class: str
    gap: float | None  # s, positiv = Auto liegt nach dem Stopp vor mir
    laps: int  # ganze Runden Unterschied (für „+1 R“)
    ghost: bool = False
    same_class: bool = True
    faster: bool = False  # schnellere Klasse


@dataclass
class DoomView:
    pos_class: int
    pos_overall: int
    now_class: int
    rng: tuple[int, int] | None  # Bereich wegen Unsicherheit (Klassenplatz)
    loss: float
    learned: bool
    menu: bool  # Standzeit aus dem Boxenmenü des Spiels
    me_frac: float
    ghost_frac: float
    unc_fracs: tuple[float, float] | None
    dots: list[Dot]
    rows: list[Row]
    in_pits: bool = False


@dataclass
class DoomSettings:
    custom: float | None = None  # eigener Boxenverlust in s (None = gelernt)
    fill: str = "geplant"  # voll | geplant | ziel
    menu: bool = True
    tyres: bool = True
    driver: bool = False
    neighbours: int = 2
    other_classes: str = "blass"  # zeigen | blass | aus
    uncertainty: bool = True


def refuel_share(st: RaceState, view, fill: str) -> float:
    """Wie viel vom Tank (0–1) beim Stopp nachgefüllt wird. ``view`` = EnergyView oder None."""
    amount, _ = _amount(st)
    if amount is None:
        return 0.5
    room = max(0.0, 1.0 - amount)
    if fill == "voll" or view is None or view.need_end is None or not view.capacity:
        return room
    need = view.need_end / view.capacity
    if fill == "geplant" and view.stops_needed and view.stops_needed > 1:
        need /= view.stops_needed
    return max(0.0, min(room, need))


def stop_time(st: RaceState, pl: PitLoss, cfg: DoomSettings, view, game: str) -> tuple[float, bool]:
    """(Standzeit in s, aus dem Boxenmenü des Spiels?)"""
    p = st.player
    if cfg.menu and p is not None and p.pit_menu_time is not None and p.pit_menu_time > 0:
        return p.pit_menu_time, True  # LMU: Schätzung des Spiels für das eingestellte Boxenmenü
    share = refuel_share(st, view, cfg.fill)
    if cfg.menu and p is not None and p.pit_menu_fuel is not None and p.fuel_capacity:
        share = max(0.0, min(1.0, p.pit_menu_fuel / p.fuel_capacity))
    t = share * pl.full_tank(st.track)
    tyres = cfg.tyres
    if cfg.menu and p is not None and p.pit_menu_tyres is not None:
        tyres = p.pit_menu_tyres
    if tyres:
        t += pl.tyre_time(st.track, game)
    if cfg.driver:
        t += DRIVER_TIME
    return t, False


def _progress(c: CarState, L: float) -> float:
    return c.laps + min(max(c.lap_dist, 0.0), L) / L


def doom_view(
    st: RaceState, pl: PitLoss, cfg: DoomSettings, view=None, game: str = "lmu"
) -> DoomView | None:
    me = st.player_car()
    L = st.track_length
    if me is None or L <= 0:
        return None
    lap_t = pl.ref.pace or me.est_lap_time or me.best_lap
    if not lap_t or lap_t <= 0:
        return None
    pass_t, learned = pl.pass_time(st.track)
    menu = False
    if cfg.custom is not None:
        loss = cfg.custom
    else:
        stand, menu = stop_time(st, pl, cfg, view, game)
        loss = pass_t + stand
    ref = pl.ref
    t_me = me.laps * lap_t + ref.time_at(me.lap_dist, lap_t, L)

    def at(t: float) -> tuple[float, float]:
        """(Fortschritt in Runden, Stelle 0–1) für die Zeit ``t`` auf meiner Runde."""
        laps = math.floor(t / lap_t)
        d = ref.dist_at(t - laps * lap_t, lap_t, L)
        return laps + d / L, d / L

    g_prog, g_frac = at(t_me - loss)
    u = UNCERTAINTY[1 if learned or cfg.custom is not None else 0]
    others = [c for c in st.cars if c.car_id != me.car_id and not c.in_garage]
    mine = [c for c in others if c.car_class == me.car_class]

    def place(prog: float, cars: list[CarState]) -> int:
        return 1 + sum(1 for c in cars if _progress(c, L) > prog)

    pos_c = place(g_prog, mine)
    pos_o = place(g_prog, others)
    now_c = me.class_position or place(_progress(me, L), mine)
    rng = None
    unc = None
    if cfg.uncertainty:
        lo_p, lo_f = at(t_me - loss - u)
        hi_p, hi_f = at(t_me - loss + u)
        a, b = place(hi_p, mine), place(lo_p, mine)
        rng = (min(a, b), max(a, b))
        unc = (lo_f, hi_f)

    # Klassen-Tempo: schnellere Klassen rot markieren
    def cls_pace(cls: str) -> float | None:
        v = [c.best_lap for c in st.cars if c.car_class == cls and c.best_lap]
        return min(v) if v else None

    my_pace = cls_pace(me.car_class)
    faster = {
        cls
        for cls in {c.car_class for c in others}
        if cls != me.car_class
        and (p := cls_pace(cls)) is not None
        and my_pace is not None
        and p < my_pace * 0.98
    }
    dots = [
        Dot((c.lap_dist / L) % 1.0, c.car_class, c.car_class == me.car_class, c.in_pits)
        for c in (mine if cfg.other_classes == "aus" else others)
    ]
    # Liste: Nachbarn um den Geist (nach Fortschritt sortiert)
    pool = mine if cfg.other_classes == "aus" else others

    def t_of(c: CarState) -> float:
        return c.laps * lap_t + ref.time_at(c.lap_dist, lap_t, L)

    g_time = t_me - loss
    ranked = sorted(pool, key=lambda c: _progress(c, L), reverse=True)
    ahead = [c for c in ranked if _progress(c, L) > g_prog]
    behind = [c for c in ranked if _progress(c, L) <= g_prog]
    k = max(1, cfg.neighbours)
    rows: list[Row] = []
    for c in [*ahead[-k:], None, *behind[:k]]:
        if c is None:
            rows.append(Row(me.number, me.driver, me.car_class, None, 0, ghost=True))
            continue
        gap = t_of(c) - g_time
        rows.append(
            Row(
                c.number,
                c.driver,
                c.car_class,
                gap,
                int(gap / lap_t) if abs(gap) >= lap_t else 0,
                same_class=c.car_class == me.car_class,
                faster=c.car_class in faster,
            )
        )
    return DoomView(
        pos_c,
        pos_o,
        now_c,
        rng,
        loss,
        learned or cfg.custom is not None,
        menu,
        (me.lap_dist / L) % 1.0,
        g_frac % 1.0,
        unc,
        dots,
        rows,
        me.in_pits,
    )
