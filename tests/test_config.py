"""Config persistence and clamping."""

from __future__ import annotations

import json
from pathlib import Path

import evdev.ecodes as e

from wayland_mouse_turbo.config import Config


def test_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    cfg = Config(
        device_name="Test Mouse",
        device_uniq="abc123",
        button_code=e.BTN_EXTRA,
        enabled=True,
        cps=42,
        delay_ms=120,
        pass_through_when_disabled=False,
    )
    cfg.save(path)
    loaded = Config.load(path)
    assert loaded.device_name == "Test Mouse"
    assert loaded.device_uniq == "abc123"
    assert loaded.button_code == e.BTN_EXTRA
    assert loaded.enabled is True
    assert loaded.cps == 42
    assert loaded.delay_ms == 120
    assert loaded.pass_through_when_disabled is False


def test_clamping(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"cps": 999, "delay_ms": -5}), encoding="utf-8")
    cfg = Config.load(path)
    assert cfg.cps == 50
    assert cfg.delay_ms == 0


def test_invalid_button_falls_back(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"button_code": 99999}), encoding="utf-8")
    cfg = Config.load(path)
    assert cfg.button_code == e.BTN_SIDE


def test_missing_file_returns_defaults(tmp_path: Path) -> None:
    cfg = Config.load(tmp_path / "nope.json")
    assert cfg.cps == 15
    assert cfg.button_code == e.BTN_SIDE
