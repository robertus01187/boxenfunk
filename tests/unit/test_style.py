"""Styles: umschalten färbt alle Overlays um, wird gespeichert, alles zeichnet sich weiter."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_overlays import FakeSource

from boxenfunk.core.tracker import SessionTracker
from boxenfunk.overlay import base, style
from boxenfunk.overlay.controller import Controller
from boxenfunk.overlay.widgets import ALL_OVERLAYS


@pytest.fixture(autouse=True)
def _reset_style():
    yield
    style.apply_style(style.DEFAULT)


def test_default_style_keeps_old_colors(qtbot):
    style.apply_style("design_3")
    assert base.PANEL_BG.getRgb() == (20, 27, 38, 225)
    assert base.ME_BG.getRgb() == (26, 110, 120, 235)
    assert base.REL_ME_BG.getRgb() == (200, 162, 74, 235)
    assert style.class_color("LMGT3").getRgb()[:3] == (60, 200, 110)
    assert "Exo" in base.font_family()


def test_switch_recolors_shared_colors_in_place(qtbot):
    panel = base.PANEL_BG  # dasselbe Objekt, das die Widgets importiert haben
    style.apply_style("design_1")
    assert panel.getRgb()[:3] == (11, 12, 15)
    assert style.class_color("Hypercar").name() == "#e8c21e"
    assert "Roboto" in base.font_family()
    style.apply_style("design_2")
    assert "Inter" in base.font_family()
    assert style.class_color("GT3").name() == "#2fe08a"
    style.apply_style("gibt-es-nicht")
    assert style.current.key == style.DEFAULT


@pytest.mark.parametrize("key", style.ORDER)
def test_all_overlays_paint_in_every_style(qtbot, key):
    style.apply_style(key)
    src = FakeSource()
    tr = SessionTracker()
    for _ in range(300):
        st = src.poll()
        tr.update(st)
    for cls in ALL_OVERLAYS:
        o = cls()
        qtbot.addWidget(o)
        o.set_data(st, tr)
        assert not o.grab().isNull()
        o.set_locked(False)
        assert not o.grab().isNull()


def test_controller_saves_and_loads_style(qtbot, tmp_path: Path):
    cfg = tmp_path / "prototyp.json"
    c = Controller(FakeSource(), cfg_path=cfg)
    qtbot.addWidget(c.window)
    assert c.style_box.currentData() == style.DEFAULT
    c.style_box.setCurrentIndex(c.style_box.findData("design_2"))
    assert style.current.key == "design_2"
    c.close()
    style.apply_style(style.DEFAULT)
    c2 = Controller(FakeSource(), cfg_path=cfg)
    qtbot.addWidget(c2.window)
    assert style.current.key == "design_2"
    assert c2.style_box.currentData() == "design_2"
    c2.close()
