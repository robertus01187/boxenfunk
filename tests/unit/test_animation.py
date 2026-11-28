"""Positionswechsel-Animationen (Standings, Relative) und Reiter „Animation“."""

from __future__ import annotations

import json
from pathlib import Path

from boxenfunk.overlay.anim import RowAnimator, y_at


def _at(draws, key):
    return [d for d in draws if d.key == key]


def test_aus_tauscht_sofort():
    a = RowAnimator("aus")
    a.frame(["a", "b"], 0.0)
    d = a.frame(["b", "a"], 0.1)
    assert {x.key: x.index for x in d} == {"b": 0, "a": 1}
    assert not a.active(0.1)


def test_gleiten_laeuft_zwischen_den_plaetzen():
    a = RowAnimator("gleiten", "normal")  # 0,6 s
    a.frame(["a", "b", "c"], 0.0)
    a.frame(["a", "c", "b"], 1.0)  # c überholt b
    mid = a.frame(["a", "c", "b"], 1.3)
    c = _at(mid, "c")[0]
    assert 1 < c.index < 2 and c.moving
    assert mid[-1].key == "c"  # Aufsteiger liegt oben
    assert a.active(1.3)
    end = a.frame(["a", "c", "b"], 2.0)
    assert _at(end, "c")[0].index == 1 and not a.active(2.0)


def test_erster_takt_ohne_animation():
    a = RowAnimator("gleiten")
    d = a.frame(["a", "b"], 5.0)
    assert all(x.alpha == 1 and not x.moving for x in d)


def test_neue_zeile_blendet_ein():
    a = RowAnimator("gleiten")
    a.frame(["a", "b"], 0.0)
    d = a.frame(["a", "b", "x"], 1.0)
    assert _at(d, "x")[0].alpha == 0


def test_leuchten_gruen_und_rot():
    a = RowAnimator("leuchten")
    a.frame(["a", "b"], 0.0, [1, 2])
    d = a.frame(["b", "a"], 1.0, [1, 2])
    assert _at(d, "b")[0].glow > 0  # gewonnen
    assert _at(d, "a")[0].glow < 0  # verloren
    assert a.active(2.0)  # leuchtet länger nach als das Gleiten dauert
    assert not a.active(3.0)


def test_ueberblenden_zeigt_alten_und_neuen_platz():
    a = RowAnimator("ueberblenden")
    a.frame(["a", "b"], 0.0)
    d = _at(a.frame(["b", "a"], 1.0), "a")
    assert sorted(x.index for x in d) == [0, 1]


def test_umlenken_mitten_im_gleiten():
    a = RowAnimator("gleiten")
    a.frame(["a", "b", "c"], 0.0)
    a.frame(["c", "a", "b"], 1.0)
    shown = _at(a.frame(["c", "a", "b"], 1.3), "c")[0].index
    d = _at(a.frame(["a", "b", "c"], 1.3), "c")[0]  # sofort zurück
    assert abs(d.index - shown) < 1e-6  # kein Sprung


def test_y_at_mit_luecken():
    ys = [0, 20, 46]  # Lücke vor der dritten Zeile
    assert y_at(ys, 1.5, 20) == 33
    assert y_at(ys, -1, 20) == -20
    assert y_at(ys, 3, 20) == 66


def test_reiter_animation_speichert_und_wirkt(qtbot, tmp_path: Path):
    from test_overlays import FakeSource

    from boxenfunk.overlay.controller import Controller

    cfg = tmp_path / "cfg.json"
    ctl = Controller(FakeSource(), cfg, tmp_path / "logos")
    qtbot.addWidget(ctl.window)
    ctl.show()
    for _ in range(3):
        ctl.tick()
    kind, tempo, preview = ctl.anim_boxes["relative"]
    kind.setCurrentIndex(kind.findData("leuchten"))
    tempo.setCurrentIndex(tempo.findData("langsam"))
    assert ctl._overlay("relative").anim.kind == "leuchten"
    assert preview.anim.tempo == "langsam"
    ctl._open_widget_settings("relative")
    preview.next_step()
    assert not preview.grab().isNull()
    saved = json.loads(cfg.read_text(encoding="utf-8"))
    assert saved["animation"]["relative"] == {"art": "leuchten", "tempo": "langsam"}
    ctl2 = Controller(FakeSource(), cfg, tmp_path / "logos")
    qtbot.addWidget(ctl2.window)
    assert ctl2._overlay("relative").anim.kind == "leuchten"
    assert ctl2._overlay("standings").anim.kind == "gleiten"
