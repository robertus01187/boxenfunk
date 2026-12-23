"""Styles: umschalten färbt alle Overlays um, wird gespeichert, alles zeichnet sich weiter."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_overlays import FakeSource

from boxenfunk.core.tracker import SessionTracker
from boxenfunk.overlay import base, style
from boxenfunk.overlay.controller import Controller
from boxenfunk.overlay.stilkarten import previews
from boxenfunk.overlay.widgets import ALL_OVERLAYS, RelativeOverlay


@pytest.fixture(autouse=True)
def _reset_style():
    yield
    style.apply_style(style.DEFAULT)


def test_default_style(qtbot):
    style.apply_style("design_3")
    assert style.current.name == "Boxenfunk"
    assert "Exo" in base.font_family()


def test_switch_recolors_shared_colors_in_place(qtbot):
    panel = base.PANEL_BG  # dasselbe Objekt, das die Widgets importiert haben
    style.apply_style("design_1")
    assert base.PANEL_BG is panel
    assert panel.getRgb()[:3] == (12, 13, 17)
    assert style.class_color("Hypercar") == style._rgba(style.STYLES["design_1"].classes["hyper"])
    assert "Roboto" in base.font_family()
    style.apply_style("design_2")
    assert "Inter" in base.font_family()
    assert style.class_color("GT3") == style._rgba(style.STYLES["design_2"].classes["gt3"])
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


def test_every_style_is_complete():
    """Jeder Style setzt dieselben Farben, sonst bliebe beim Umschalten eine vom vorigen stehen."""
    roles = set(style.STYLES[style.DEFAULT].colors)
    names = set()
    for key in style.ORDER:
        st = style.STYLES[key]
        assert set(st.colors) == roles, key
        assert len(st.drivers) == len(base.DRIVERS)
        assert st.hint
        names.add(st.name)
    assert len(names) == len(style.ORDER)


def test_text_is_readable_on_rows():
    """Weiße Schrift auf den Zeilen und der eigenen Zeile: Kontrast mindestens 4,5."""

    def lum(c):
        def f(v):
            return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

        return 0.2126 * f(c.redF()) + 0.7152 * f(c.greenF()) + 0.0722 * f(c.blueF())

    for key in style.ORDER:
        style.apply_style(key)
        for bg in (base.ROW_A, base.ROW_B, base.ME_BG, base.REL_ME_BG):
            assert (lum(base.WHITE) + 0.05) / (lum(bg) + 0.05) >= 4.5, key


def test_style_cards_choose_style(qtbot, tmp_path: Path):
    c = Controller(FakeSource(), cfg_path=tmp_path / "prototyp.json")
    qtbot.addWidget(c.window)
    cards = c.style_cards.cards
    assert cards[style.DEFAULT].isChecked()
    cards["design_4"].click()
    assert style.current.key == "design_4"
    c.style_box.setCurrentIndex(c.style_box.findData("design_1"))
    assert cards["design_1"].isChecked() and not cards["design_4"].isChecked()
    c.close()


def test_previews_keep_current_style(qtbot):
    style.apply_style("design_2")
    pics = previews(style.ORDER)
    assert style.current.key == "design_2"
    images = [pics[k].toImage() for k in style.ORDER]
    assert all(a != b for a, b in zip(images, images[1:], strict=False))


@pytest.mark.parametrize("scale", [0.4, 0.62, 0.77, 1.0, 1.33])
def test_relative_shows_seven_rows_at_every_size(qtbot, scale):
    o = RelativeOverlay(scale)
    qtbot.addWidget(o)
    o.relayout()
    assert o.slots == 7
