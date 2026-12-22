"""Widget „Strategie“: wann rein, was passiert beim Stopp, wo komme ich raus, wer fährt wann.

Nach dem Entwurf design/strategie-einstellungen.html (T6, W-01/W-02). Bausteine: Zeitleiste
(gefahrene Stints dunkler, geplante gestreift, Boxenfenster grün, weißer Strich = jetzt),
nächster Stopp, Standzeit, Platz nach dem Stopp, Fahrerplan, Stopps übrig.

Rechnung in ``strategy/planer.py``, Stint-Liste in ``strategy/stints.py``.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPen

from boxenfunk.core.pitloss import PitLoss
from boxenfunk.model.race_state import SessionKind
from boxenfunk.overlay.base import DIM, ME, PANEL_BG, WHITE, YELLOW, Overlay, ov_font, text
from boxenfunk.overlay.options import Opt, common_look
from boxenfunk.strategy.planer import PlanSettings, StrategyView, strategy_view
from boxenfunk.strategy.stints import Stint, StintLog

RIGHT = Qt.AlignmentFlag.AlignRight
CENTER = Qt.AlignmentFlag.AlignHCenter
LEFT = Qt.AlignmentFlag.AlignLeft

DRIVER_COLORS = ("#4fc3f7", "#ffb21e", "#b388ff", "#7bd88f")
CHIP_BG = QColor(255, 255, 255, 28)
SOFT = QColor(255, 255, 255, 190)
LINE = QColor(255, 255, 255, 28)
UNKNOWN = QColor("#7d8794")  # Stint vor dem Start von Boxenfunk

BLOCKS = (
    ("tl", "Zeitleiste", "Das Rennen als Balken: gefahrene, aktueller und geplante Stints"),
    ("next", "Nächster Stopp", "Boxenfenster: früheste bis späteste Runde"),
    ("stop", "Standzeit", "Was beim nächsten Stopp passiert und wie lange es dauert"),
    ("rej", "Nach dem Stopp", "Wo du nach dem Stopp rauskommst und hinter/vor wem"),
    ("drv", "Fahrerplan", "Fahrzeit je Fahrer"),
    ("left", "Stopps übrig", "Wie viele Stopps noch bis ins Ziel, mit Spar-Tipp"),
)
# Höhe je Baustein in Schriftgrößen (ohne Fahrerplan, der hängt von der Fahrerzahl ab)
HEIGHTS = {"tl": 2.55, "next": 3.0, "stop": 3.0, "rej": 3.0, "left": 1.9}
RULED = ("stop", "rej", "drv")  # Trennlinie darüber wie im Entwurf


def clock(sec: float) -> str:
    m = max(0, round(sec / 60))
    return f"{m // 60}:{m % 60:02d}"


def short_name(name: str) -> str:
    """Vorname, wie im Entwurf („Lena bleibt (Doppel)“)."""
    return name.split()[0] if name.split() else ""


def _num(v: float, digits: int = 1) -> str:
    return f"{v:.{digits}f}".replace(".", ",")


class StrategyOverlay(Overlay):
    key = "strategie"
    title = "Strategie"
    default_on = False
    can_stretch_h = False
    TAB_COLS = {"Allgemein": (3, 3)}
    OPTIONS = (
        Opt(
            "zeitleiste",
            "Zeitleiste zeigt",
            "choice",
            "ganz",
            choices=(("ganz", "Ganzes Rennen"), ("2h", "Nächste 2 h")),
        ),
        Opt(
            "erkennen",
            "Fahrerwechsel erkennen",
            "bool",
            True,
            hint="Erkennt am Namen des Fahrers im Auto, wer gerade fährt.",
        ),
        Opt(
            "doppel",
            "Doppel-Stints planen",
            "bool",
            True,
            hint="Fahrer bleibt für zwei Stints drin, wenn möglich.",
        ),
        Opt(
            "reserve",
            "Sicherheit im Tank",
            "float",
            0.3,
            lo=0,
            hi=2,
            step=0.1,
            suffix=" Rd",
            hint="So viele Runden sollen beim Reinkommen noch übrig sein.",
        ),
        Opt(
            "reifen",
            "Neue Reifen unter",
            "slider",
            50,
            lo=20,
            hi=90,
            suffix=" %",
            hint="Neue Reifen beim Stopp einplanen, wenn sie sonst den nächsten Stint mit weniger "
            "Gummi beenden würden. Nur LMU; verrät das Spiel dein Boxenmenü, gilt das.",
        ),
        Opt(
            "bausteine",
            "Bausteine",
            "order",
            ("tl", "next", "stop", "rej", "drv"),
            "Bausteine",
            BLOCKS,
            note="Bausteine mit der Maus ziehen: oben = Ablage (ausgeblendet), unten = im Widget, "
            "von oben nach unten.",
        ),
        *(
            Opt(
                f"fahrer{i}",
                f"Farbe Fahrer {i}",
                "color",
                c,
                "Fahrer",
                hint="In der Reihenfolge, in der die Fahrer im Rennen zum ersten Mal fahren.",
            )
            for i, c in enumerate(DRIVER_COLORS, 1)
        ),
        Opt("fenster", "Boxenfenster", "color", "#3ddc54", "Farben & Hintergrund"),
        Opt("jetzt", "Jetzt-Markierung", "color", "#ffffff", "Farben & Hintergrund"),
        *common_look("Farben & Hintergrund"),
    )

    def __init__(self, scale: float = 1.0) -> None:
        super().__init__(scale)
        # Im Programm laufen beide im Controller mit (auch wenn das Widget aus ist)
        self.log = StintLog()
        self.pitloss = PitLoss()
        self.own_learner = True
        self._view: StrategyView | None = None
        self._calc_at: tuple | None = None

    # -- Vorschau im Einstellfenster --

    def preview_setup(self, state) -> None:
        """Beispiel wie im Entwurf: drei Fahrer, zwei Stints sind schon gefahren."""
        me = state.player_car()
        now = state.session_time
        self.own_learner = False
        self.log = StintLog()
        self.log.stints = [
            Stint("Lena S.", 0.0, 0, now * 0.42, 10),
            Stint("Marco D.", now * 0.43, 10, now * 0.8, 20),
            Stint(me.driver if me else "Du", now * 0.81, 0),
        ]

    # -- Größe --

    @property
    def fs(self) -> float:
        return 16.0 * self.scale

    def _blocks(self) -> list[str]:
        return list(self.opt("bausteine") or ())

    def _block_h(self, k: str) -> float:
        if k == "drv":
            n = len(self._view.drivers) if self._view is not None else 1
            return max(1, n) * 1.4
        return HEIGHTS[k]

    def _total_h(self) -> float:
        blocks = self._blocks()
        if self._view is None or not blocks:
            return 3.0
        h = 0.5 + 0.6 + sum(self._block_h(k) for k in blocks) + 0.5 * (len(blocks) - 1)
        return h + 0.5 * sum(1 for i, k in enumerate(blocks) if i and k in RULED)

    def preferred_size(self) -> tuple[float, float]:
        return 430 / 16 * self.fs, self._total_h() * self.fs

    def min_size(self) -> tuple[float, float]:
        return 300 / 16 * self.fs, self._total_h() * self.fs

    # -- Daten --

    def settings(self) -> PlanSettings:
        return PlanSettings(
            double=bool(self.opt("doppel")),
            detect=bool(self.opt("erkennen")),
            tyres_below=float(self.opt("reifen")) / 100,
            reserve=float(self.opt("reserve")),
        )

    def set_opts(self, vals: dict) -> None:
        self._calc_at = None  # sofort neu rechnen
        super().set_opts(vals)

    def on_data(self) -> None:
        st, tr = self.state, self.tracker
        if st is None or tr is None:
            self._view = None
            self._calc_at = None
            return
        if self.own_learner:
            self.log.update(st)
            self.pitloss.update(st)
        # Zweimal pro Sekunde reicht, der Plan ändert sich langsam
        slot = (id(self.log), st.player_id, int(st.session_time * 2))
        if slot == self._calc_at:
            return
        self._calc_at = slot
        game = "iracing" if st.sim.lower().startswith("ir") else "lmu"
        self._view = strategy_view(st, tr, self.log, self.pitloss, self.settings(), game)

    def _driver_color(self, name: str) -> QColor:
        names = self.log.drivers()
        if name not in names:
            return UNKNOWN
        i = names.index(name) % len(DRIVER_COLORS)
        return self.col(f"fahrer{i + 1}", QColor(DRIVER_COLORS[i]))

    # -- Zeichnen --

    def paint_overlay(self, p: QPainter) -> None:
        s = self.fs
        w, h = float(self.width()), float(self.height())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.bg(PANEL_BG))
        p.drawRoundedRect(QRectF(0, 0, w, h), 0.375 * s, 0.375 * s)
        v = self._view
        blocks = self._blocks()
        if v is None or not blocks:
            p.setFont(ov_font(0.85 * s, 600))
            race = self.state is not None and self.state.session_kind == SessionKind.RENNEN
            msg = "Strategie gibt es nur im Rennen"
            if race:
                msg = "Wartet auf die ersten gezählten Runden …"
            if not blocks:
                msg = "Keine Bausteine gewählt"
            text(p, 0, 0, w, h, msg, DIM, CENTER)
            return
        x, y, iw = 0.7 * s, 0.5 * s, w - 1.4 * s
        for i, k in enumerate(blocks):
            if i and k in RULED:
                p.setPen(QPen(LINE, 1))
                p.drawLine(QPointF(x, y), QPointF(x + iw, y))
                y += 0.5 * s
            getattr(self, f"_p_{k}")(p, x, y, iw, v)
            y += (self._block_h(k) + 0.5) * s

    def _label(self, p: QPainter, x, y, w, h, s) -> None:
        p.setFont(ov_font(0.75 * self.fs, 600))
        text(p, x, y, w, h, s.upper(), SOFT)

    def _p_tl(self, p: QPainter, x, y, w, v: StrategyView) -> None:
        s = self.fs
        if self.opt("zeitleiste") == "2h":
            a = max(0.0, v.now - 1800.0)
            b = a + 7200.0
        else:
            a, b = 0.0, max(v.total, v.now + 1.0)
        bar = QRectF(x, y, w, 1.5 * s)

        def px(t: float) -> float:
            return x + w * max(0.0, min(1.0, (t - a) / (b - a)))

        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 20))
        p.drawRoundedRect(bar, 3, 3)
        p.setClipRect(bar)
        for g in v.segments:
            if g.t1 <= a or g.t0 >= b:
                continue
            r = QRectF(px(g.t0), y, max(1.0, px(g.t1) - px(g.t0)), 1.5 * s)
            c = QColor(self._driver_color(g.driver))
            if g.kind == "done":  # gefahren: blasser und dunkler
                hh, sat, val, _ = c.getHsv()
                c = QColor.fromHsv(max(0, hh), sat // 2, int(val * 0.75))
            elif g.kind == "plan":
                c.setAlphaF(0.55)
            p.fillRect(r, c)
            if g.kind == "plan":  # geplant: gestreift
                p.save()
                p.setClipRect(r, Qt.ClipOperation.IntersectClip)
                p.setPen(QPen(QColor(0, 0, 0, 40), 0.18 * s))
                step = 0.5 * s
                k = r.left() - r.height()
                while k < r.right():
                    p.drawLine(QPointF(k, r.bottom()), QPointF(k + r.height(), r.top()))
                    k += step
                p.restore()
            name = short_name(g.driver)
            p.setFont(ov_font(0.72 * s, 700))
            if name and QFontMetricsF(p.font()).horizontalAdvance(name) + 4 < r.width():
                text(p, r.x(), r.y(), r.width(), r.height(), name, QColor(0, 0, 0, 205), CENTER)
            p.fillRect(QRectF(r.right() - 1, y, 2, 1.5 * s), QColor(0, 0, 0, 136))
        if v.window_t is not None and v.window_t[1] > a and v.window_t[0] < b:
            c = self.col("fenster", QColor("#3ddc54"))
            x0, x1 = px(v.window_t[0]), px(v.window_t[1])
            if x1 - x0 < 6:  # ganz kurzes Fenster trotzdem sichtbar
                x0, x1 = x1 - 3, x1 + 3
            fill = QColor(c)
            fill.setAlphaF(0.3)
            p.setBrush(fill)
            p.setPen(QPen(c, 2))
            p.drawRoundedRect(QRectF(x0, y + 1, x1 - x0, 1.5 * s - 2), 2, 2)
        p.fillRect(QRectF(px(v.now) - 1, y, 3, 1.5 * s), self.col("jetzt", QColor("#ffffff")))
        p.restore()
        # Beschriftung: volle Stunden (ganzes Rennen) bzw. alle 30 Minuten
        p.setFont(ov_font(0.68 * s, 600))
        c = QColor(255, 255, 255, 166)
        ty = y + 1.6 * s
        for label, t in self._ticks(a, b):
            tw = QFontMetricsF(p.font()).horizontalAdvance(label) + 2
            tx = min(max(x, px(t) - tw / 2), x + w - tw)
            text(p, tx, ty, tw, 0.95 * s, label, c, CENTER)

    def _ticks(self, a: float, b: float) -> list[tuple[str, float]]:
        if self.opt("zeitleiste") == "2h":
            return [(clock(a + k * 1800), a + k * 1800) for k in range(5)]
        hours = b / 3600
        step = next((k for k in (0.25, 0.5, 1, 2, 3, 4, 6) if hours / k <= 6), 6)
        out = []
        k = 0.0
        while k * 3600 <= b + 1:
            label = f"{k:g} h" if step >= 1 else clock(k * 3600)
            out.append((label, k * 3600))
            k += step
        return out

    def _p_next(self, p: QPainter, x, y, w, v: StrategyView) -> None:
        s = self.fs
        self._label(p, x, y, w, 1.8 * s, "Nächster Stopp")
        p.setFont(ov_font(1.45 * s, 700))
        col = self.col("fenster", QColor("#3ddc54"))
        if v.window is None:
            text(p, x, y, w, 1.8 * s, "keiner nötig", col, RIGHT)
            p.setFont(ov_font(0.9 * s, 600))
            n = math.ceil(v.laps_end)
            text(p, x, y + 1.8 * s, w, 1.2 * s, f"reicht für die letzten {n} Runden", WHITE, RIGHT)
            return
        lo, hi = v.window
        if v.laps_to <= 1:
            text(p, x, y, w, 1.8 * s, "diese Runde", YELLOW, RIGHT)
        else:
            span = f"Runde {lo}–{hi}" if lo != hi else f"Runde {hi}"
            text(p, x, y, w, 1.8 * s, span, col, RIGHT)
        self._label(p, x, y + 1.8 * s, w, 1.2 * s, "spätestens in")
        p.setFont(ov_font(1.0 * s, 600))
        word = "Runde" if v.laps_to == 1 else "Runden"
        msg = f"{v.laps_to} {word} · ca. {clock(v.time_to)} h"
        text(p, x, y + 1.8 * s, w, 1.2 * s, msg, WHITE, RIGHT)

    def _p_stop(self, p: QPainter, x, y, w, v: StrategyView) -> None:
        s = self.fs
        self._label(p, x, y, w, 1.4 * s, "Standzeit")
        p.setFont(ov_font(1.15 * s, 700))
        if v.window is None:
            text(p, x, y, w, 1.4 * s, "–", WHITE, RIGHT)
            return
        text(p, x, y, w, 1.4 * s, f"≈ {v.stand:.0f} s", WHITE, RIGHT)
        chips = []
        if v.stand_menu:
            chips.append(("laut", "Boxenmenü"))
        if v.kind == "energy":
            chips.append(("Tanken", f"{v.fill * 100:.0f} % VE"))
        elif v.fill_amount is not None:
            chips.append(("Tanken", f"{v.fill_amount:.0f} L"))
        if v.tyres is not None:
            chips.append(("Reifen", "4 neu" if v.tyres else "bleiben"))
        if v.next_driver and len(v.drivers) > 1:
            name = short_name(v.next_driver)
            chips.append(("Fahrer", f"→ {name}" if v.driver_change else f"{name} bleibt (Doppel)"))
        cx = x
        for a, b in chips:
            f1, f2 = ov_font(0.8 * s, 600), ov_font(0.8 * s, 700)
            wa = QFontMetricsF(f1).horizontalAdvance(a + " ")
            wb = QFontMetricsF(f2).horizontalAdvance(b)
            cw = wa + wb + 0.8 * s
            if cx + cw > x + w + 1:
                break
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(CHIP_BG)
            p.drawRoundedRect(QRectF(cx, y + 1.65 * s, cw, 1.2 * s), 3, 3)
            p.setFont(f1)
            text(p, cx + 0.4 * s, y + 1.65 * s, wa + 2, 1.2 * s, a, WHITE)
            p.setFont(f2)
            text(p, cx + 0.4 * s + wa, y + 1.65 * s, wb + 4, 1.2 * s, b, WHITE)
            cx += cw + 0.3 * s

    def _p_rej(self, p: QPainter, x, y, w, v: StrategyView) -> None:
        s = self.fs
        self._label(p, x, y, w, 1.4 * s, "Nach dem Stopp")
        r = v.rejoin
        p.setFont(ov_font(1.15 * s, 700))
        if v.window is None or r is None:
            msg = "–"
            if v.yellow and v.window is not None:
                msg = "Prognose ungültig (Gelb)"
                p.setFont(ov_font(0.9 * s, 700))
            text(p, x, y, w, 1.4 * s, msg, YELLOW if v.yellow else WHITE, RIGHT)
            return
        tail = f" (jetzt P{r.now_class})"
        small = ov_font(0.85 * s, 600)
        tw = QFontMetricsF(small).horizontalAdvance(tail)
        text(p, x, y, w - tw - 2, 1.4 * s, f"P{r.pos_class}", WHITE, RIGHT)
        p.setFont(small)
        text(p, x, y, w, 1.4 * s, tail, QColor(255, 255, 255, 178), RIGHT)
        # Reihe: Auto davor – Abstand – Du – Abstand – Auto dahinter
        me = next((i for i, q in enumerate(r.rows) if q.ghost), None)
        if me is None:
            return
        ahead = r.rows[me - 1] if me > 0 else None
        behind = r.rows[me + 1] if me + 1 < len(r.rows) else None
        parts: list[tuple[str, str]] = []
        if ahead is not None:
            parts += [("car", self._car(ahead)), ("gap", self._gap(ahead))]
        parts.append(("me", "Du"))
        if behind is not None:
            parts += [("gap", self._gap(behind)), ("car", self._car(behind))]
        cx = x
        f = ov_font(0.92 * s, 600)
        p.setFont(f)
        fm = QFontMetricsF(f)
        for kind, t in parts:
            pad = 0.0 if kind == "gap" else 0.4 * s
            tw = fm.horizontalAdvance(t) + 2 * pad
            if cx + tw > x + w + 1:
                break
            if kind != "gap":
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(ME if kind == "me" else CHIP_BG)
                p.drawRoundedRect(QRectF(cx, y + 1.6 * s, tw, 1.3 * s), 3, 3)
            c = WHITE if kind != "gap" else QColor(255, 255, 255, 178)
            text(p, cx + pad, y + 1.6 * s, tw + 2, 1.3 * s, t, c)
            cx += tw + 0.5 * s

    @staticmethod
    def _car(row) -> str:
        last = row.name.split()[-1] if row.name.split() else ""
        return f"#{row.number} {last}"

    @staticmethod
    def _gap(row) -> str:
        if row.gap is None:
            return ""
        if row.laps:
            return f"{'+' if row.laps > 0 else '−'}{abs(row.laps)} Rd"
        return f"{'+' if row.gap > 0 else '−'}{_num(abs(row.gap))} s"

    def _p_drv(self, p: QPainter, x, y, w, v: StrategyView) -> None:
        s = self.fs
        if not v.drivers:
            self._label(p, x, y, w, 1.4 * s, "Fahrer werden noch erkannt …")
            return
        for i, d in enumerate(v.drivers):
            ry = y + i * 1.4 * s
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self._driver_color(d.name))
            p.drawRoundedRect(QRectF(x, ry + 0.4 * s, 0.62 * s, 0.62 * s), 2, 2)
            weight = 800 if d.driving else 600
            p.setFont(ov_font(0.88 * s, weight))
            hhmm = clock(d.seconds)
            text(p, x, ry, w, 1.4 * s, hhmm, WHITE, RIGHT)
            tw = QFontMetricsF(p.font()).horizontalAdvance("00:00")
            name = d.name + (" · fährt" if d.driving else "")
            fm = QFontMetricsF(p.font())
            nw = w - tw - 6.5 * s
            text(
                p,
                x + 1.1 * s,
                ry,
                nw,
                1.4 * s,
                fm.elidedText(name, Qt.TextElideMode.ElideRight, nw),
                WHITE,
            )
            p.setFont(ov_font(0.75 * s, 600))
            text(p, x, ry, w - tw - 0.6 * s, 1.4 * s, "gefahren", QColor(255, 255, 255, 178), RIGHT)

    def _p_left(self, p: QPainter, x, y, w, v: StrategyView) -> None:
        s = self.fs
        self._label(p, x, y, w, 1.8 * s, "Stopps übrig")
        p.setFont(ov_font(1.45 * s, 700))
        n = str(v.stops)
        text(p, x, y, w, 1.8 * s, n, WHITE, RIGHT)
        if v.save_per_lap is not None:
            nw = QFontMetricsF(p.font()).horizontalAdvance(n)
            p.setFont(ov_font(0.78 * s, 600))
            what = "% VE" if v.kind == "energy" else "% Tank"
            tip = f"−{_num(v.save_per_lap * 100, 2)} {what} pro Runde = 1 Stopp weniger"
            col = self.col("fenster", QColor("#3ddc54"))
            text(p, x, y, w - nw - 0.7 * s, 1.8 * s, tip, col, RIGHT)
