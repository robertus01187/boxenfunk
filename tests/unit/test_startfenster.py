"""Startfenster: alle Widgets als Kacheln, Situationen, Voreinstellungen, Einstellungen."""

from __future__ import annotations

import json
from pathlib import Path

from test_overlays import FakeSource

from boxenfunk.overlay import system
from boxenfunk.overlay.controller import PRESETS, Controller


def _ctl(qtbot, tmp_path: Path) -> Controller:
    c = Controller(FakeSource(), tmp_path / "cfg.json", tmp_path / "logos")
    qtbot.addWidget(c.window)
    return c


def test_every_widget_has_a_card_and_settings(qtbot, tmp_path: Path):
    c = _ctl(qtbot, tmp_path)
    assert set(c.checks) == {o.key for o in c.overlays}
    assert set(c.widget_dialogs) == {o.key for o in c.overlays}
    for o in c.overlays:
        for sit, _ in PRESETS:
            assert (o.key, sit) in c.sit_buttons
    for key in ("standings", "relative"):
        assert key in c.anim_boxes
    c.show()
    for page in range(c.pages.count()):
        c.pages.setCurrentIndex(page)
        assert not c.window.grab().isNull()
    for key in c.widget_dialogs:
        c._open_widget_settings(key)
        assert c.widget_dialogs[key][0].isVisible()
    c.close()


def test_switch_on_card_and_situation_letters(qtbot, tmp_path: Path):
    c = _ctl(qtbot, tmp_path)
    c.show()
    c.tick()
    cur = c.preset
    c.checks["delta"].setChecked(False)
    assert c.enabled["delta"] is False
    assert not c.sit_buttons[("delta", cur)].isChecked()
    other = next(k for k, _ in PRESETS if k != cur)
    c.sit_buttons[("reifen", other)].click()  # war an -> aus
    saved = json.loads((tmp_path / "cfg.json").read_text(encoding="utf-8"))
    assert saved["spiele"]["lmu"]["presets"][other]["an"]["reifen"] is False
    assert c.enabled["reifen"] is True  # aktive Voreinstellung unverändert
    c._edit_preset(other)
    assert c.preset == other and c.preset_mode == other
    assert c.enabled["reifen"] is False
    assert not c.preset_rows[other][2].isEnabled()
    c._edit_preset("auto")
    assert c.preset_mode == "auto"
    c.close()


def test_hotkey_actions_and_settings(qtbot, tmp_path: Path):
    c = _ctl(qtbot, tmp_path)
    c.show()
    for _ in range(3):
        c.tick()
    assert any(o.isVisible() for o in c.overlays)
    c._on_hotkey("overlays")
    assert not any(o.isVisible() for o in c.overlays)
    c._on_hotkey("overlays")
    assert any(o.isVisible() for o in c.overlays)
    c._on_hotkey("verschieben")
    assert c.move_btn.isChecked()
    c._on_hotkey("verschieben")
    assert not c.move_btn.isChecked()
    c.auto_update_cb.setChecked(False)
    saved = json.loads((tmp_path / "cfg.json").read_text(encoding="utf-8"))
    assert saved["update_auto"] is False
    assert c.autostart_cb.isEnabled() == system.autostart_possible()
    c.close()
