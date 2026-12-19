"""Shared constants and button metadata."""

from __future__ import annotations

import evdev.ecodes as e

APP_NAME = "wayland-mouse-turbo"
APP_ID = "io.github.wayland_mouse_turbo"

VIRTUAL_DEVICE_PREFIX = "wayland-mouse-turbo-virtual"

TRIGGER_BUTTONS: list[tuple[str, int]] = [
    ("BTN_SIDE", e.BTN_SIDE),
    ("BTN_EXTRA", e.BTN_EXTRA),
    ("BTN_LEFT", e.BTN_LEFT),
    ("BTN_RIGHT", e.BTN_RIGHT),
    ("BTN_MIDDLE", e.BTN_MIDDLE),
]
if hasattr(e, "BTN_FORWARD"):
    TRIGGER_BUTTONS.append(("BTN_FORWARD", e.BTN_FORWARD))
if hasattr(e, "BTN_BACK"):
    TRIGGER_BUTTONS.append(("BTN_BACK", e.BTN_BACK))

BUTTON_CODE_TO_NAME: dict[int, str] = {code: name for name, code in TRIGGER_BUTTONS}
BUTTON_NAME_TO_CODE: dict[str, int] = {name: code for name, code in TRIGGER_BUTTONS}

MOUSE_BUTTON_CODES: set[int] = {
    e.BTN_LEFT,
    e.BTN_RIGHT,
    e.BTN_MIDDLE,
    e.BTN_SIDE,
    e.BTN_EXTRA,
    getattr(e, "BTN_FORWARD", -1),
    getattr(e, "BTN_BACK", -1),
    e.BTN_TASK,
}
MOUSE_BUTTON_CODES.discard(-1)
