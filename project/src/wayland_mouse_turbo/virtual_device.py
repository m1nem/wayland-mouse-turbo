"""uinput virtual device backend with pressed-button tracking."""

from __future__ import annotations

import logging
import threading

import evdev
import evdev.ecodes as e
from evdev import UInput

from .constants import VIRTUAL_DEVICE_PREFIX

log = logging.getLogger(__name__)


class VirtualDevice:
    """Thread-safe uinput device cloned from a physical mouse.

    Every EV_KEY press/release written through this class is tracked so that
    close() can release all buttons, preventing stuck buttons on exit.
    """

    def __init__(self, source: evdev.InputDevice, suffix: str = "") -> None:
        self._lock = threading.RLock()
        self._pressed: set[int] = set()
        self._closed = False

        name = f"{VIRTUAL_DEVICE_PREFIX}-{suffix}" if suffix else VIRTUAL_DEVICE_PREFIX
        self._ui = UInput.from_device(
            source,
            name=name,
            phys=f"{VIRTUAL_DEVICE_PREFIX}/phys",
            filtered_types=(e.EV_SYN, e.EV_FF, e.EV_LED, e.EV_SND),
        )
        log.info("Created virtual device %s", self._ui.device.path)

    def write_event(self, event: evdev.InputEvent) -> None:
        with self._lock:
            if self._closed:
                return
            if event.type == e.EV_KEY:
                if event.value == 1:
                    self._pressed.add(event.code)
                elif event.value == 0:
                    self._pressed.discard(event.code)
            self._ui.write_event(event)

    def write(self, etype: int, code: int, value: int) -> None:
        with self._lock:
            if self._closed:
                return
            if etype == e.EV_KEY:
                if value == 1:
                    self._pressed.add(code)
                elif value == 0:
                    self._pressed.discard(code)
            self._ui.write(etype, code, value)

    def syn(self) -> None:
        with self._lock:
            if not self._closed:
                self._ui.syn()

    def press(self, code: int) -> None:
        self.write(e.EV_KEY, code, 1)
        self.syn()

    def release(self, code: int) -> None:
        self.write(e.EV_KEY, code, 0)
        self.syn()

    def release_all(self) -> None:
        with self._lock:
            if self._closed:
                return
            for code in sorted(self._pressed):
                self._ui.write(e.EV_KEY, code, 0)
            if self._pressed:
                self._ui.syn()
            self._pressed.clear()

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            try:
                for code in sorted(self._pressed):
                    self._ui.write(e.EV_KEY, code, 0)
                if self._pressed:
                    self._ui.syn()
                self._pressed.clear()
            except OSError:
                log.exception("Failed to release virtual buttons during close")
            finally:
                try:
                    self._ui.close()
                except OSError:
                    log.exception("Failed to close uinput device")

    @property
    def pressed_buttons(self) -> frozenset[int]:
        with self._lock:
            return frozenset(self._pressed)

    def __enter__(self) -> "VirtualDevice":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
