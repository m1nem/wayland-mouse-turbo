"""Device enumeration tests: virtual-device filtering, feedback-loop prevention."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import evdev.ecodes as e

from wayland_mouse_turbo import device_manager
from wayland_mouse_turbo.constants import VIRTUAL_DEVICE_PREFIX


def _fake_device(
    *,
    name: str,
    bustype: int = e.BUS_USB,
    phys: str = "usb-0000:00:1d.0-1/input0",
    keys: list[int] | None = None,
) -> MagicMock:
    dev = MagicMock()
    dev.name = name
    dev.phys = phys
    dev.uniq = ""
    dev.path = "/dev/input/event99"
    dev.info.bustype = bustype
    dev.capabilities.return_value = {
        e.EV_KEY: keys if keys is not None else [e.BTN_LEFT, e.BTN_SIDE],
        e.EV_REL: [e.REL_X, e.REL_Y],
    }
    return dev


def test_virtual_device_is_skipped() -> None:
    virtual = _fake_device(name=f"{VIRTUAL_DEVICE_PREFIX}-1234")
    physical = _fake_device(name="Real Mouse")

    with patch.object(device_manager.evdev, "list_devices", return_value=["/dev/input/event1", "/dev/input/event2"]), \
         patch.object(device_manager, "InputDevice", side_effect=[virtual, physical]):
        result = device_manager.list_mouse_devices()

    assert len(result) == 1
    assert result[0].name == "Real Mouse"


def test_bus_virtual_is_skipped() -> None:
    virtual = _fake_device(name="Some Virtual Mouse", bustype=e.BUS_VIRTUAL)
    physical = _fake_device(name="Real Mouse", bustype=e.BUS_USB)

    with patch.object(device_manager.evdev, "list_devices", return_value=["/dev/input/event1", "/dev/input/event2"]), \
         patch.object(device_manager, "InputDevice", side_effect=[virtual, physical]):
        result = device_manager.list_mouse_devices()

    assert len(result) == 1
    assert result[0].name == "Real Mouse"


def test_keyboard_without_mouse_buttons_is_skipped() -> None:
    keyboard = _fake_device(name="Keyboard", keys=[e.KEY_A, e.KEY_B])
    mouse = _fake_device(name="Mouse", keys=[e.BTN_LEFT])

    with patch.object(device_manager.evdev, "list_devices", return_value=["/dev/input/event1", "/dev/input/event2"]), \
         patch.object(device_manager, "InputDevice", side_effect=[keyboard, mouse]):
        result = device_manager.list_mouse_devices()

    assert [d.name for d in result] == ["Mouse"]


def test_identity_resolution_prefers_uniq() -> None:
    dev = MagicMock()
    dev.path = "/dev/input/event7"
    dev.name = "Mouse"
    dev.phys = "usb-1"
    dev.uniq = "UNIQ123"
    dev.bustype = e.BUS_USB
    dev.buttons = (e.BTN_LEFT,)

    with patch.object(device_manager, "list_mouse_devices", return_value=[dev]):
        path = device_manager.resolve_device_path(
            path="/dev/input/event99", name="Mouse", phys="usb-1", uniq="UNIQ123"
        )
    assert path == "/dev/input/event7"
