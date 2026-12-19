"""Physical input device enumeration and identity-based resolution."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Iterable

import evdev
import evdev.ecodes as e
from evdev import InputDevice

from .constants import (
    MOUSE_BUTTON_CODES,
    TRIGGER_BUTTONS,
    VIRTUAL_DEVICE_PREFIX,
)

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class DeviceInfo:
    path: str
    name: str
    phys: str
    uniq: str
    bustype: int
    buttons: tuple[int, ...] = field(default_factory=tuple)

    @property
    def display_name(self) -> str:
        suffix = f" [{self.phys}]" if self.phys else ""
        return f"{self.name}{suffix}"


def is_virtual_device(dev: InputDevice) -> bool:
    """Return True for our own uinput device or any virtual input device."""
    if dev.name.startswith(VIRTUAL_DEVICE_PREFIX):
        return True
    if VIRTUAL_DEVICE_PREFIX in (dev.phys or ""):
        return True
    if dev.info.bustype == e.BUS_VIRTUAL:
        return True
    return False


def _capability_buttons(dev: InputDevice) -> tuple[int, ...]:
    keys = dev.capabilities().get(e.EV_KEY, [])
    return tuple(sorted(code for code in keys if code in MOUSE_BUTTON_CODES))


def list_mouse_devices() -> list[DeviceInfo]:
    result: list[DeviceInfo] = []
    for path in evdev.list_devices():
        try:
            dev = InputDevice(path)
        except (OSError, PermissionError) as exc:
            log.debug("Cannot open %s: %s", path, exc)
            continue
        try:
            if is_virtual_device(dev):
                continue
            buttons = _capability_buttons(dev)
            if not buttons:
                continue
            result.append(
                DeviceInfo(
                    path=dev.path,
                    name=dev.name or path,
                    phys=dev.phys or "",
                    uniq=dev.uniq or "",
                    bustype=dev.info.bustype,
                    buttons=buttons,
                )
            )
        finally:
            dev.close()
    result.sort(key=lambda d: d.display_name.lower())
    return result


def resolve_device_path(
    *,
    path: str = "",
    name: str = "",
    phys: str = "",
    uniq: str = "",
) -> str | None:
    devices = list_mouse_devices()
    if uniq:
        for dev in devices:
            if dev.uniq == uniq:
                return dev.path
    if phys:
        for dev in devices:
            if dev.phys == phys:
                return dev.path
    if name:
        matches = [d for d in devices if d.name == name]
        if matches:
            return matches[0].path
    if path:
        for dev in devices:
            if dev.path == path:
                return dev.path
    return None


def find_button_name(code: int) -> str:
    for name, value in TRIGGER_BUTTONS:
        if value == code:
            return name
    return f"0x{code:x}"


def iter_button_choices() -> Iterable[tuple[str, int]]:
    yield from TRIGGER_BUTTONS
