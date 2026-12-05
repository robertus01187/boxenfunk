"""Widget „Circle of Doom“: Wo komme ich raus, wenn ich jetzt an die Box fahre?

Nach dem Entwurf design/circle-of-doom-einstellungen.html (W-47): oben der Platz nach dem Stopp
(Klasse und gesamt, auf Wunsch mit Bereich wegen Unsicherheit), darunter der Kreis (eine Runde
der Strecke, Strich oben = Start/Ziel, weißer Punkt = du jetzt, gestrichelt = du nach dem Stopp,
roter Bogen = Zeit, die der Stopp kostet, gelb = Unsicherheit) und/oder die Liste der Autos direkt
davor und dahinter. Anzeige wählbar: Kreis + Liste, nur Kreis, nur Liste.

Rechnung in ``core/pitloss.py`` (nach TinyPedal ``track_map`` Boxenausfahrt-Vorhersage).
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPen

from boxenfunk.core.pitloss import DoomSettings, DoomView, PitLoss, doom_view
from boxenfunk.core.views import energy_view
from boxenfunk.overlay.base import DIM, PANEL_BG, WHITE, Overlay, ov_font, text
from boxenfunk.overlay.options import Opt, common_look
from boxenfunk.overlay.style import class_color

RIGHT = Qt.AlignmentFlag.AlignRight
CENTER = Qt.AlignmentFlag.AlignHCenter

LOSS_ARC = QColor(226, 73, 59, 85)  # #e2493b55
UNC_ARC = QColor(255, 178, 30, 140)  # #ffb21e, Deckkraft .55
RING = QColor(255, 255, 255, 34)
FAST = QColor("#ffb4ab")  # schnellere Klasse
ME_ROW = QColor(255, 255, 255, 31)


def fmt_gap(gap: float | None, laps: int) -> str:
    if gap is None:
        return ""
    if laps:
        return f"{'+' if laps > 0 else '−'}{abs(laps)} R"
    return f"{'+' if gap > 0 else '−'}{abs(gap):.1f} s".replace(".", ",")


class DoomOverlay(Overlay):
    key = "cod"
    title = "Circle of Doom"
    default_on = False
    needs_driver = True  # beim Zuschauen gibt es keinen eigenen Stopp zu planen
    can_stretch_h = False  # Höhe ergibt sich aus Breite und Inhalt
    size_at = 3  # Größe/Breite im Einstellfenster nach den ersten drei Einstellungen (Entwurf)
    TAB_COLS = {"Rechnung": (3, 4)}  # zwei Spalten wie im Entwurf
    OPTIONS = (
        Opt(
            "anzeige",
            "Anzeige",
            "choice",
            "beides",
            choices=(("beides", "Kreis + Liste"), ("kreis", "Nur Kreis"), ("liste", "Nur Liste")),
        ),
        Opt(
            "nachbarn",
            "Nachbarn",
            "choice",
            "2",
            choices=(("1", "1"), ("2", "2"), ("3", "3")),
            hint="Wie viele Autos davor und dahinter in der Liste",
        ),
        Opt(
            "klassen",
            "Andere Klassen",
            "choice",
            "blass",
            choices=(("zeigen", "zeigen"), ("blass", "blass"), ("aus", "ausblenden")),
        ),
        *common_look("Allgemein", bright=False)[2:],  # Deckkraft (wie im Entwurf)
        *common_look("Allgemein", bright=False)[:2],  # Schrift, Schmal (wie alle Widgets)
        Opt(
            "verlust",
            "Boxenverlust",
            "choice",
            "gelernt",
            "Rechnung",
            (("gelernt", "Gelernt"), ("eigen", "Eigener Wert")),
            hint="Zeit, die ein Stopp kostet: Boxengasse + Standzeit. „Gelernt“ misst Boxenfunk "
            "bei jedem deiner Stopps (je Strecke, wird gespeichert), bis dahin gilt ein Startwert.",
        ),
        Opt(
            "eigener_wert",
            "Eigener Wert",
            "float",
            62.0,
            "Rechnung",
            lo=15,
            hi=120,
            step=0.5,
            suffix=" s",
            hint="Gilt, wenn bei Boxenverlust „Eigener Wert“ gewählt ist.",
        ),
        Opt(
            "tanken",
            "Tanken bis",
            "choice",
            "geplant",
            "Rechnung",
            (("voll", "voll"), ("geplant", "wie geplant"), ("ziel", "nur bis Ziel")),
            hint="Mit welcher Tankmenge die Standzeit gerechnet wird. „Wie geplant“: was bis zum "
            "Ende fehlt, gleichmäßig auf die nötigen Stopps verteilt. „Nur bis Ziel“: nur so viel, "
            "wie bis zum Ende fehlt.",
        ),
        Opt(
            "boxenmenue",
            "Aus Boxenmenü übernehmen",
            "bool",
            True,
            "Rechnung",
            hint="Liest, was im Boxenmenü des Spiels gerade eingestellt ist (wenn das Spiel es "
            "verrät). LMU: die Standzeit, die das Spiel selbst schätzt. iRacing: Tankmenge und "
            "Reifenwechsel.",
        ),
        Opt("reifen", "Reifenwechsel einrechnen", "bool", True, "Rechnung"),
        Opt("fahrer", "Fahrerwechsel einrechnen", "bool", False, "Rechnung"),
        Opt(
            "unsicherheit",
            "Unsicherheit zeigen",
            "bool",
            True,
            "Rechnung",
            hint="Zeigt einen Bereich, weil der Boxenverlust nie ganz genau ist",
        ),
    )

    def __init__(self, scale: float = 1.0) -> None:
        super().__init__(scale)
        self.pitloss = PitLoss()
        self.own_learner = True  # im Programm lernt der Controller (auch wenn das Widget aus ist)
        self._view: DoomView | None = None
        self._frozen: DoomView | None = None

    # -- Größe --

    @property
    def fs(self) -> float:
        return 16.0 * self.scale

    def _base_w(self) -> float:
        return 20.0 * self.fs  # 320 px bei M wie im Entwurf

    def _height_for(self, w: float) -> float:
        fs = self.fs
        pad_t, pad_b, gap = 0.55 * fs, 0.65 * fs, 0.5 * fs
        h = pad_t + 3.1 * fs  # Kopf
        mode = self.opt("anzeige") or "beides"
        if mode != "liste":
            h += gap + (w - 1.4 * fs)  # Kreis (quadratisch)
        if mode != "kreis":
            n = 2 * int(self.opt("nachbarn") or 2) + 1
            h += gap + n * 1.55 * fs
        h += gap + 1.2 * fs + pad_b  # Zeile Boxenverlust
        return h

    def preferred_size(self) -> tuple[float, float]:
        w = self._base_w()
        return w, self._height_for(w)

    def min_size(self) -> tuple[float, float]:
        w = 14.0 * self.fs
        return w, self._height_for(w)

    def relayout(self) -> None:
        mw, _ = self.min_size()
        w = max(mw, self._base_w() * self.stretch_w)
        h = self._height_for(w)
        if (int(w), int(h)) != (self.width(), self.height()):
            self.setFixedSize(max(10, int(w)), max(10, int(h)))

    # -- Daten --

    def settings(self) -> DoomSettings:
        return DoomSettings(
            custom=float(self.opt("eigener_wert") or 62.0)
            if self.opt("verlust") == "eigen"
            else None,
            fill=self.opt("tanken") or "geplant",
            menu=bool(self.opt("boxenmenue")),
            tyres=bool(self.opt("reifen")),
            driver=bool(self.opt("fahrer")),
            neighbours=int(self.opt("nachbarn") or 2),
            other_classes=self.opt("klassen") or "blass",
            uncertainty=bool(self.opt("unsicherheit")),
        )

    def on_data(self) -> None:
        st = self.state
        if st is None or self.tracker is None:
            self._view = None
            return
        if self.own_learner:
            self.pitloss.update(st)
        game = "iracing" if st.sim.lower().startswith("ir") else "lmu"
        p = st.player
        view = None
        if p is not None:
            kind = "energy" if p.energy is not None and p.energy > 0 else "fuel"
            try:
                view = energy_view(st, self.tracker, kind)
            except Exception:
                view = None
        v = doom_view(st, self.pitloss, self.settings(), view, game)
        if v is not None and v.in_pits and self._frozen is not None:
            # In der Boxengasse: die Vorhersage von der Einfahrt stehen lassen
            f = self._frozen
            f.in_pits = True
            self._view = f
            return
        self._view = v
        if v is not None:
            self._frozen = v

    # -- Zeichnen --

    def paint_overlay(self, p: QPainter) -> None:
        v = self._view
        s = self.fs
        w, h = float(self.width()), float(self.height())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.bg(PANEL_BG))
        p.drawRoundedRect(QRectF(0, 0, w, h), 0.4 * s, 0.4 * s)
        if v is None:
            p.setFont(ov_font(0.85 * s, 600))
            text(p, 0, 0, w, h, "Wartet auf die erste Runde …", DIM, CENTER)
            return
        padx, y = 0.7 * s, 0.55 * s
        iw = w - 2 * padx
        gap = 0.5 * s
        # Kopf
        p.setFont(ov_font(0.72 * s, 600))
        lab = "IN DER BOX → RAUS AUF" if v.in_pits else "BOX JETZT → RAUS AUF"
        text(p, padx, y, iw, 1.0 * s, lab, QColor(255, 255, 255, 190))
        big = f"P{v.pos_class}"
        p.setFont(ov_font(1.9 * s, 700))
        bw = QFontMetricsF(p.font()).horizontalAdvance(big)
        text(p, padx, y + 1.0 * s, bw + 4, 2.0 * s, big, WHITE)
        p.setFont(ov_font(0.85 * s, 600))
        text(
            p,
            padx + bw + 0.3 * s,
            y + 1.35 * s,
            iw,
            1.6 * s,
            f"Klasse · P{v.pos_overall} gesamt",
            QColor(255, 255, 255, 205),
        )
        if v.rng is not None:
            lo, hi = v.rng
            p.setFont(ov_font(0.8 * s, 600))
            c = QColor(255, 255, 255, 205)
            text(p, padx, y, iw, 1.1 * s, "evtl.", c, RIGHT)
            text(
                p,
                padx,
                y + 1.0 * s,
                iw,
                1.1 * s,
                f"P{lo}–P{hi}" if lo != hi else f"P{lo}",
                c,
                RIGHT,
            )
        y += 3.1 * s
        mode = self.opt("anzeige") or "beides"
        if mode != "liste":
            y += gap
            self._circle(p, QRectF(padx, y, iw, iw), v)
            y += iw
        if mode != "kreis":
            y += gap
            y = self._list(p, padx, y, iw, v)
        # Boxenverlust
        y = h - 0.65 * s - 1.2 * s
        p.setFont(ov_font(0.78 * s, 600))
        c = QColor(255, 255, 255, 190)
        src = (
            "(eigener Wert)"
            if self.opt("verlust") == "eigen"
            else ("(gelernt)" if v.learned else "(Startwert)")
        )
        if v.menu:
            src += " · Boxenmenü"
        text(p, padx, y, iw, 1.2 * s, f"Boxenverlust {src}", c)
        text(p, padx, y, iw, 1.2 * s, f"{v.loss:.1f} s".replace(".", ","), c, RIGHT)

    def _circle(self, p: QPainter, r: QRectF, v: DoomView) -> None:
        k = r.width() / 220.0
        cx, cy = r.center().x(), r.center().y()
        R = 88 * k

        def pt(f: float, rr: float = R) -> QPointF:
            import math

            a = (f % 1.0) * math.tau - math.pi / 2
            return QPointF(cx + rr * math.cos(a), cy + rr * math.sin(a))

        ring = QRectF(cx - R, cy - R, 2 * R, 2 * R)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(RING, 10 * k))
        p.drawEllipse(ring)

        def arc(f1: float, f2: float, col: QColor, width: float, cap=Qt.PenCapStyle.FlatCap):
            span = (f2 - f1) % 1.0
            pen = QPen(col, width)
            pen.setCapStyle(cap)
            p.setPen(pen)
            p.drawArc(ring, round((90 - (f1 % 1.0) * 360) * 16), round(-span * 360 * 16))

        arc(v.ghost_frac, v.me_frac, LOSS_ARC, 10 * k)
        if v.unc_fracs is not None:
            arc(v.unc_fracs[0], v.unc_fracs[1], UNC_ARC, 14 * k, Qt.PenCapStyle.RoundCap)
        p.setPen(QPen(WHITE, 2 * k))
        p.drawLine(pt(0, R - 12 * k), pt(0, R + 12 * k))
        mode = self.opt("klassen") or "blass"
        for d in v.dots:
            if not d.same_class and mode == "aus":
                continue
            p.setOpacity(0.35 if not d.same_class and mode == "blass" else 1.0)
            p.setPen(QPen(QColor("#111111"), 1.5 * k))
            p.setBrush(class_color(d.color_class))
            p.drawEllipse(pt(d.frac), 5 * k, 5 * k)
        p.setOpacity(1.0)
        pen = QPen(WHITE, 2.5 * k)
        pen.setDashPattern([3 / 2.5, 2 / 2.5])
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(pt(v.ghost_frac), 8 * k, 8 * k)
        p.setPen(QPen(QColor("#111111"), 2 * k))
        p.setBrush(WHITE)
        p.drawEllipse(pt(v.me_frac), 7.5 * k, 7.5 * k)
        # Mitte
        p.setFont(ov_font(30 * k, 700))
        text(p, r.x(), cy - 8 * k - 22 * k, r.width(), 30 * k, f"P{v.pos_class}", WHITE, CENTER)
        p.setFont(ov_font(12 * k, 600))
        text(
            p,
            r.x(),
            cy + 2 * k,
            r.width(),
            16 * k,
            "nach dem Stopp",
            QColor(255, 255, 255, 190),
            CENTER,
        )
        p.setFont(ov_font(11 * k, 600))
        text(
            p,
            r.x(),
            cy + 21 * k,
            r.width(),
            15 * k,
            f"jetzt P{v.now_class}",
            QColor(255, 255, 255, 153),
            CENTER,
        )

    def _list(self, p: QPainter, x: float, y: float, w: float, v: DoomView) -> float:
        s = self.fs
        rh = 1.55 * s
        mode = self.opt("klassen") or "blass"
        n = 2 * int(self.opt("nachbarn") or 2) + 1
        rows = v.rows
        # Platz für die volle Zeilenzahl, auch wenn am Feldende weniger Autos da sind
        for i, r in enumerate(rows[:n]):
            ry = y + i * rh
            dim = not r.same_class and mode == "blass" and not r.ghost
            if r.ghost:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(ME_ROW)
                p.drawRoundedRect(QRectF(x, ry + 0.05 * s, w, rh - 0.1 * s), 3, 3)
            p.setOpacity(0.45 if dim else 1.0)
            cx = x + 0.35 * s + 0.275 * s
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(WHITE if r.ghost else class_color(r.car_class))
            p.drawEllipse(QPointF(cx, ry + rh / 2), 0.275 * s, 0.275 * s)
            weight = 800 if r.ghost else 600
            p.setFont(ov_font(0.92 * s, weight))
            nx = x + 0.35 * s + 0.55 * s + 0.45 * s
            text(p, nx, ry, 2.6 * s, rh, f"#{r.number}", WHITE)
            name = "Du (nach Stopp)" if r.ghost else _short(r.name)
            col = WHITE
            if r.faster and not r.ghost:
                col = FAST
                name += f" · {r.car_class}"
            gap = f"P{v.pos_class}" if r.ghost else fmt_gap(r.gap, r.laps)
            gw = QFontMetricsF(p.font()).horizontalAdvance(gap) + 0.8 * s
            mx = nx + 2.6 * s + 0.45 * s
            fm = QFontMetricsF(p.font())
            name = fm.elidedText(name, Qt.TextElideMode.ElideRight, max(10.0, x + w - gw - mx))
            text(p, mx, ry, x + w - gw - mx, rh, name, col)
            text(p, x, ry, w - 0.35 * s, rh, gap, WHITE, RIGHT)
            p.setOpacity(1.0)
        return y + n * rh


def _short(name: str) -> str:
    """Nur der Nachname (wie im Entwurf); „Du“ und Einzelnamen bleiben."""
    parts = name.split()
    return parts[-1] if len(parts) > 1 else name
