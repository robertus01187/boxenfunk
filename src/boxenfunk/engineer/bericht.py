"""Rechnet aus den gesammelten Daten die Zahlen für die Renningenieur-Seite und schreibt sie.

Die Seite selbst (``seite.html``, nach dem abgenommenen Entwurf design/renningenieur.html) ist eine
einzelne Datei ohne Internet-Zugriff. Hier entsteht nur das Datenpaket dafür.
"""

from __future__ import annotations

import base64
import json
import math
import statistics
from datetime import datetime
from pathlib import Path

from boxenfunk import __version__
from boxenfunk.core.pitloss import DEFAULT_PASS, DRIVER_TIME
from boxenfunk.engineer.sammler import Lap, Race
from boxenfunk.strategy.planer import RESERVE, _count_stops

TEMPLATE = Path(__file__).with_name("seite.html")
MARKER = "/*DATEN*/null"
FONT = Path(__file__).parent.parent / "overlay" / "fonts" / "Exo2.ttf"
FONT_MARKER = "/*SCHRIFT*/"
SLOW = 1.07  # Runden über 107 % der typischen Runde zählen nicht als sauber (Gelb, Dreher)
TOO_MUCH = 2.0  # Runden Rest beim Stopp, ab denen es „viel Luft“ heißt


def _median(v: list[float]) -> float | None:
    return statistics.median(v) if v else None


def _mean(v: list[float]) -> float | None:
    return statistics.fmean(v) if v else None


def _clean(laps: list[Lap], typical: float | None) -> list[float]:
    return [
        x.time
        for x in laps
        if x.time and not x.kind and (typical is None or x.time <= typical * SLOW)
    ]


def build(race: Race, title: str = "", live: bool = False) -> dict:
    """Datenpaket für die Seite."""
    typical = _median([x.time for x in race.laps if x.time and not x.kind])
    drivers = race.log.drivers()
    index = {d: i for i, d in enumerate(drivers)}
    stops = {s.stint: s for s in race.stops}
    stints = []
    for n, s in enumerate(race.log.stints):
        laps = [x for x in race.laps if x.stint == n]
        if not s.known and not laps:
            continue
        clean = _clean(laps, typical)
        times = [x.time for x in laps if x.time]
        stop = stops.get(n)
        start_level = race.start_level.get(n) if s.known else None
        end_level = stop.level_in if stop is not None else race.level if s.t1 is None else None
        count = len(laps)
        part = race.frac if s.t1 is None else 0.0
        used = per = None
        if start_level is not None and end_level is not None and count:
            used = max(0.0, start_level - end_level)
            per = used / (count + part) if used else None
        pts = [x.points for x in laps if x.points is not None]
        stints.append(
            {
                "nr": len(stints) + 1,
                "n": n,
                "d": index.get(s.driver, -1),
                "known": s.known,
                "t0": s.t0,
                "t1": s.t1,
                "laps": count,
                "avg": _mean(times),
                "clean": _mean(clean),
                "best": min(times) if times else None,
                "sd": statistics.stdev(clean) if len(clean) > 2 else None,
                "used": used,
                "per": per,
                "left": end_level if stop is not None else None,
                "points": sum(pts) if pts else None,
                "stop": None
                if stop is None
                else {
                    "stand": stop.stand,
                    "lane": stop.t_out - stop.t_in,
                    "tyres": stop.tyres,
                    "swap": stop.driver_change,
                    "fill": None
                    if stop.level_out is None or stop.level_in is None
                    else stop.level_out - stop.level_in,
                },
            }
        )
    out = {
        "titel": title,
        "live": live,
        "version": __version__,
        "id": f"{race.sim}|{race.track}|{round(race.start_wall / 600)}",
        "sim": race.sim,
        "track": race.track,
        "car": race.car,
        "number": race.number,
        "cls": race.car_class,
        "datum": datetime.fromtimestamp(race.start_wall).strftime("%d.%m.%Y"),
        "now": race.now,
        "end": race.end,
        "finished": race.finished,
        "kind": "VE" if race.level_kind == "energy" else "Tank",
        "typical": typical,
        "drivers": drivers,
        "stints": stints,
        "laps": [
            {
                "no": x.no,
                "lt": x.time,
                "k": x.kind or ("slow" if x.time and typical and x.time > typical * SLOW else ""),
                "d": index.get(x.driver, -1),
                "s": x.stint,
                "pos": x.pos,
                "tt": x.track_temp,
                "at": x.air_temp,
                "r": round(x.rain, 2),
            }
            for x in race.laps
        ],
        "others": [
            {"lap": o.lap, "num": o.number, "name": o.driver, "ahead": o.ahead} for o in race.others
        ],
    }
    _split_stops(out)
    out["plans"] = _plans(race, out)
    out["tips"] = _tips(out)
    return out


def _split_stops(out: dict) -> None:
    """Standzeit aufteilen: Was ein Stopp nur zum Auffüllen kostet, ist gemessen; der Rest bei
    Stopps mit Fahrer- oder Reifenwechsel ist die Zeit dafür."""
    stops = [s["stop"] for s in out["stints"] if s["stop"]]
    plain = [
        x["stand"] / x["fill"]
        for x in stops
        if not x["swap"] and not x["tyres"] and x["fill"] and x["fill"] > 0.3 and x["stand"] > 5
    ]
    rate = _median(plain)
    extra = []
    for x in stops:
        fuel = min(x["stand"], rate * x["fill"]) if rate and x["fill"] else None
        x["fuel_t"] = fuel
        if fuel is not None and x["swap"]:
            extra.append(x["stand"] - fuel)
    out["fill_t"] = rate
    # Was ein Stopp außer dem Stehen kostet: Ein- und Ausfahrtsrunde gegenüber normalen Runden
    by_no = {x["no"]: x for x in out["laps"]}
    lost = []
    for s in out["stints"]:
        last = max((x["no"] for x in out["laps"] if x["s"] == s["n"]), default=None)
        a, b = by_no.get(last), by_no.get(last + 1) if last is not None else None
        if s["stop"] and a and b and a["lt"] and b["lt"] and out["typical"]:
            lost.append(a["lt"] + b["lt"] - 2 * out["typical"] - s["stop"]["stand"])
    out["pass_t"] = _median([x for x in lost if 5 < x < 120])
    out["swap_t"] = _median([e for e in extra if e > 0])


def _plans(race: Race, out: dict) -> list[dict]:
    """Varianten für den Rest des Rennens, mit den gemessenen Werten gerechnet."""
    pace = out["typical"]
    pers = [s["per"] for s in out["stints"] if s["per"] and s["laps"] >= 5]
    cur = race.log.current
    if race.finished or not pace or not pers or race.level is None or cur is None:
        return []
    per = sum(pers) / len(pers)
    stops = [s["stop"] for s in out["stints"] if s["stop"]]
    stand = out["fill_t"] or _median([x["stand"] for x in stops]) or 40.0
    loss = stand + (out["pass_t"] or DEFAULT_PASS)
    swap = out["swap_t"] or DRIVER_TIME
    names = out["drivers"]

    def laps_left(n: int) -> int | None:
        if race.max_laps:
            return max(0, race.max_laps - (race.laps[-1].no if race.laps else 0))
        if race.end is None:
            return None
        t = race.end - race.now - n * loss
        return math.ceil(max(0.0, t) / pace + race.frac - 1e-6)

    def need(per_lap: float) -> tuple[int, int, int, int] | None:
        first = max(1, math.floor(race.level / per_lap + race.frac - RESERVE))
        tank = max(1, math.floor(1.0 / per_lap - RESERVE))
        for n in range(60):
            total = laps_left(n)
            if total is None:
                return None
            if _count_stops(total, first, tank) <= n:
                return n, total, first, tank
        return None

    base = need(per)
    if base is None or base[1] <= 0:
        return []
    n0, total, first, tank = base
    if n0 == 0:
        return [_plan("a", "Weiter wie bisher", 0, [total], [], 0.0, "Es reicht bis ins Ziel.")]

    def split(n: int, total: int, first: int) -> list[int]:
        rest, out_ = total - min(first, total), [min(first, total)]
        for i in range(n):
            k = math.ceil(rest / (n - i))
            out_.append(k)
            rest -= k
        return out_

    def order(n: int, double: bool) -> list[str]:
        from boxenfunk.strategy.planer import _order

        return _order(race.log, race.now, n, double)

    def swaps(o: list[str]) -> int:
        seq = [cur.driver, *o]
        return sum(1 for a, b in zip(seq, seq[1:], strict=False) if a != b)

    plans = []
    single = order(n0, False)
    time_a = n0 * loss + swaps(single) * swap
    unit = "% VE" if out["kind"] == "VE" else "% Tank"
    text = "Gleiches Tempo und gleicher Verbrauch wie bisher"
    text += ", Fahrerwechsel bei jedem Stopp." if len(names) > 1 else "."
    plans.append(_plan("a", "Weiter wie bisher", n0, split(n0, total, first), single, time_a, text))
    # Ein Stopp weniger: so viel müsste man pro Runde sparen
    total_b = laps_left(n0 - 1)
    if total_b:
        # Vorhandene VE + (n−1) volle Füllungen müssen für den Rest reichen
        target = (race.level + n0 - 1) / max(0.1, total_b - race.frac + RESERVE)
        # Jede Füllung wird in ganzen Runden gefahren: Ziel so lange senken, bis es wirklich passt
        while target > per * 0.85:
            got = need(target)
            if got is not None and got[0] <= n0 - 1:
                break
            target *= 0.998
        save = per - target
        if 0 < save <= per * 0.12:
            o = order(n0 - 1, False)
            first_b = max(1, math.floor(race.level / target + race.frac - RESERVE))
            time_b = (n0 - 1) * loss + swaps(o) * swap
            gain = time_a - time_b
            limit = gain / max(1, total_b)
            text = (
                f"Pro Runde {_de(save * 100, 2)} {unit} weniger verbrauchen "
                f"({_de(target * 100, 2)} statt {_de(per * 100, 2)}). Lohnt sich, solange das "
                f"weniger als {_de(limit, 2)} s pro Runde kostet."
            )
            plans.append(
                _plan("b", "Sparen: 1 Stopp weniger", n0 - 1, split(n0 - 1, total_b, first_b), o,
                      time_b, text)
            )  # fmt: skip
    if len(names) > 1 and n0 > 1:
        o = order(n0, True)
        if swaps(o) < swaps(single):
            fewer = swaps(single) - swaps(o)
            text = (
                f"Jeder fährt zwei Stints am Stück: {fewer} Fahrerwechsel weniger "
                f"(je ca. {_de(swap, 0)} s)."
            )
            time_c = n0 * loss + swaps(o) * swap
            plans.append(_plan("c", "Doppel-Stints", n0, split(n0, total, first), o, time_c, text))
    best = min(p["time"] for p in plans)
    for p in plans:
        p["delta"] = p["time"] - best
        p["order"] = [names.index(d) if d in names else -1 for d in p["order"]]
    return plans


def _plan(k, name, stops, laps, order, time, text) -> dict:
    return {
        "k": k, "name": name, "stops": stops, "laps": laps, "order": order, "time": time,
        "text": text, "delta": 0.0,
    }  # fmt: skip


def _de(v: float, digits: int = 1) -> str:
    return f"{v:.{digits}f}".replace(".", ",")


def _tips(out: dict) -> list[list[str]]:
    """Hinweise, nur aus gemessenen Werten."""
    tips: list[list[str]] = []
    done = [s for s in out["stints"] if s["stop"] and s["left"] is not None and s["per"]]
    unit = "% VE" if out["kind"] == "VE" else "% Tank"
    names = out["drivers"]
    if done:
        s = min(done, key=lambda x: x["left"] / x["per"])
        r = s["left"] / s["per"]
        if r < 1:
            tips.append(
                ["⛽", f"Stint {s['nr']} war am knappsten: {_de(s['left'] * 100)} {unit} übrig, "
                 f"das sind {_de(r)} Runden.",
                 "Bei einer Runde mehr wäre das Auto stehen geblieben."]
            )  # fmt: skip
        much = [x for x in done if x["left"] / x["per"] > TOO_MUCH]
        if much:
            ids = ", ".join(str(x["nr"]) for x in much)
            tips.append(
                ["⛽", f"Bei Stint {ids} war noch Luft für mehr als {TOO_MUCH:.0f} Runden.",
                 "Dort hättet ihr länger draußen bleiben oder schneller fahren können."]
            )  # fmt: skip
    per_driver = []
    for i, name in enumerate(names):
        own = [s for s in out["stints"] if s["d"] == i]
        laps = [x["lt"] for x in out["laps"] if x["d"] == i and not x["k"] and x["lt"]]
        use = [s["per"] for s in own if s["per"] and s["laps"] >= 5]
        if len(laps) >= 5:
            per_driver.append((name, statistics.fmean(laps), statistics.stdev(laps), _mean(use)))
    if len(per_driver) > 1:
        fast = min(per_driver, key=lambda x: x[1])
        second = sorted(per_driver, key=lambda x: x[1])[1]
        calm = min(per_driver, key=lambda x: x[2])
        tips.append(
            ["⏱", f"{fast[0]} fährt im Schnitt am schnellsten, {_de(second[1] - fast[1], 2)} s pro "
             f"Runde vor {second[0]}.",
             f"Am gleichmäßigsten fährt {calm[0]} (± {_de(calm[2], 2)} s)."]
        )  # fmt: skip
        used = [x for x in per_driver if x[3]]
        if len(used) > 1:
            lo, hi = min(used, key=lambda x: x[3]), max(used, key=lambda x: x[3])
            if hi[3] - lo[3] > 0.0002:
                tips.append(
                    ["💧", f"{lo[0]} verbraucht am wenigsten: {_de(lo[3] * 100, 2)} {unit} pro Runde.",
                     f"{hi[0]} braucht {_de(hi[3] * 100, 2)}."]
                )  # fmt: skip
    if out["swap_t"]:
        tips.append(
            ["🔁", f"Ein Fahrerwechsel kostet euch ca. {_de(out['swap_t'], 0)} s zusätzlich.",
             "Doppel-Stints sparen diese Zeit."]
        )  # fmt: skip
    for p in out["plans"]:
        if p["k"] == "b":
            tips.append(["💡", "Ein Stopp weniger ist möglich.", p["text"]])
    return tips


def _finite(v):
    """Unendliche und ungültige Zahlen durch „fehlt“ ersetzen (gibt es in JSON nicht)."""
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, dict):
        return {k: _finite(x) for k, x in v.items()}
    if isinstance(v, list | tuple):
        return [_finite(x) for x in v]
    return v


def _font_css() -> str:
    """Schrift in die Seite packen, damit sie ohne Internet und auf jedem PC gleich aussieht."""
    try:
        raw = base64.b64encode(FONT.read_bytes()).decode("ascii")
    except OSError:
        return ""
    return (
        f'@font-face{{font-family:"Exo 2";font-weight:100 900;src:url(data:font/ttf;base64,{raw})}}'
    )


def render(data: dict) -> str:
    """Seite mit eingesetzten Daten. Namen kommen von fremden Spielern aus dem Netz: ``<`` wird
    verschlüsselt, damit nichts davon als Seiten-Code gelten kann."""
    payload = json.dumps(_finite(data), ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    payload = payload.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    page = TEMPLATE.read_text(encoding="utf-8")
    if page.count(MARKER) != 1:
        raise ValueError("seite.html ohne Platz für die Daten")
    return page.replace(FONT_MARKER, _font_css()).replace(MARKER, payload)


def write(data: dict, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(data), encoding="utf-8")
    return path
