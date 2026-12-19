"""Virtual device pressed-button tracking and shutdown release."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import evdev.ecodes as e

from wayland_mouse_turbo.virtual_device import VirtualDevice


def test_close_releases_all_tracked_buttons() -> None:
    fake_ui = MagicMock()
    source = MagicMock()

    with patch(
        "wayland_mouse_turbo.virtual_device.UInput.from_device",
        return_value=fake_ui,
    ):
        vdev = VirtualDevice(source, suffix="test")
        vdev.press(e.BTN_SIDE)
        vdev.press(e.BTN_LEFT)
        assert vdev.pressed_buttons == frozenset({e.BTN_SIDE, e.BTN_LEFT})

        vdev.close()
        vdev.close()

    released_codes = {
        call.args[1]
        for call in fake_ui.write.call_args_list
        if len(call.args) >= 3 and call.args[0] == e.EV_KEY and call.args[2] == 0
    }
    assert e.BTN_SIDE in released_codes
    assert e.BTN_LEFT in released_codes
    fake_ui.close.assert_called_once()


def test_forwarded_event_tracking() -> None:
    fake_ui = MagicMock()
    source = MagicMock()

    with patch(
        "wayland_mouse_turbo.virtual_device.UInput.from_device",
        return_value=fake_ui,
    ):
        vdev = VirtualDevice(source)
        event = MagicMock()
        event.type = e.EV_KEY
        event.code = e.BTN_EXTRA
        event.value = 1
        vdev.write_event(event)
        assert vdev.pressed_buttons == frozenset({e.BTN_EXTRA})

        event.value = 0
        vdev.write_event(event)
        assert vdev.pressed_buttons == frozenset()

        vdev.close()
