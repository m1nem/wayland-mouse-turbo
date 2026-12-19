"""Input worker: grab physical device, forward events, run rapidfire engine."""

from __future__ import annotations

import logging
import os
import select
import threading
from typing import Callable

import evdev
import evdev.ecodes as e
from evdev import InputDevice

from .config import Config
from .constants import VIRTUAL_DEVICE_PREFIX
from .device_manager import resolve_device_path
from .rapidfire import RapidfireEngine, State
from .virtual_device import VirtualDevice

log = logging.getLogger(__name__)

StatusCallback = Callable[[str, str], None]


class InputWorker(threading.Thread):
    def __init__(self, config: Config, status_cb: StatusCallback | None = None) -> None:
        super().__init__(name="input-worker", daemon=True)
        self._config = config.copy()
        self._status_cb = status_cb
        self._stop = threading.Event()

        self._device: InputDevice | None = None
        self._virtual: VirtualDevice | None = None
        self._engine: RapidfireEngine | None = None
        self._teardown_lock = threading.Lock()
        self._teardown_done = False

    def stop(self) -> None:
        self._stop.set()
        engine = self._engine
        if engine is not None:
            engine.stop()

    def status(self, state: str, detail: str = "") -> None:
        if self._status_cb is not None:
            try:
                self._status_cb(state, detail)
            except Exception:
                log.exception("Status callback failed")

    def run(self) -> None:
        while not self._stop.is_set():
            device = self._open_device()
            if device is None:
                self.status("disconnected", "Waiting for selected device…")
                self._stop.wait(1.0)
                continue

            self._device = device
            try:
                self._virtual = VirtualDevice(device, suffix=str(os.getpid()))
                self._engine = RapidfireEngine(
                    self._virtual,
                    self._config.button_code,
                    cps=self._config.cps,
                    delay_ms=self._config.delay_ms,
                    press_duty=self._config.press_duty,
                    on_state_change=self._on_engine_state,
                )
                self._grab_device(device)
                self._sync_active_buttons(device)
                self.status("connected", device.name)
                self._read_loop(device)
            except (OSError, PermissionError, ValueError) as exc:
                log.warning("Input device error: %s", exc)
                self.status("disconnected", str(exc))
            finally:
                self._teardown()

            if not self._stop.is_set():
                self.status("disconnected", "Device disconnected; retrying…")
                self._stop.wait(1.0)

        self.status("stopped", "")

    def _open_device(self) -> InputDevice | None:
        path = resolve_device_path(
            path=self._config.device_path,
            name=self._config.device_name,
            phys=self._config.device_phys,
            uniq=self._config.device_uniq,
        )
        if not path:
            log.warning("Selected device not found")
            return None
        try:
            device = InputDevice(path)
        except (OSError, PermissionError) as exc:
            log.warning("Cannot open %s: %s", path, exc)
            return None
        if device.name.startswith(VIRTUAL_DEVICE_PREFIX):
            log.error("Refusing to open our own virtual device %s", path)
            device.close()
            return None
        return device

    def _grab_device(self, device: InputDevice) -> None:
        try:
            device.grab()
            log.info("Grabbed %s (%s)", device.path, device.name)
        except OSError as exc:
            raise OSError(
                f"Could not grab {device.path}: {exc}. "
                "Is another program (or another instance) using it?"
            ) from exc

    def _sync_active_buttons(self, device: InputDevice) -> None:
        if self._virtual is None:
            return
        try:
            active = device.active_keys()
        except OSError:
            return
        trigger = self._config.button_code
        for code in active:
            if code == trigger:
                if self._config.enabled or not self._config.pass_through_when_disabled:
                    continue
            self._virtual.press(code)

    def _teardown(self) -> None:
        with self._teardown_lock:
            if self._teardown_done:
                return
            self._teardown_done = True

        log.info("Tearing down input worker")
        engine = self._engine
        self._engine = None
        if engine is not None:
            engine.stop()

        virtual = self._virtual
        self._virtual = None
        if virtual is not None:
            virtual.release_all()
            virtual.close()

        device = self._device
        self._device = None
        if device is not None:
            try:
                device.ungrab()
            except OSError:
                pass
            try:
                device.close()
            except OSError:
                pass

    def _read_loop(self, device: InputDevice) -> None:
        assert self._virtual is not None
        assert self._engine is not None

        while not self._stop.is_set():
            try:
                readable, _, _ = select.select([device.fd], [], [], 0.2)
            except (OSError, ValueError):
                break
            if not readable:
                continue

            try:
                events = list(device.read())
            except OSError:
                break

            for event in events:
                if self._stop.is_set():
                    break
                if event.type == e.EV_SYN and event.code == e.SYN_DROPPED:
                    continue
                if event.type == e.EV_KEY and event.code == self._config.button_code:
                    self._handle_trigger_event(event)
                else:
                    self._virtual.write_event(event)

    def _handle_trigger_event(self, event: evdev.InputEvent) -> None:
        assert self._engine is not None
        assert self._virtual is not None

        if self._config.enabled:
            if event.value == 1:
                self._engine.on_physical_press()
            elif event.value == 0:
                self._engine.on_physical_release()
            return

        if self._config.pass_through_when_disabled:
            self._virtual.write_event(event)

    def _on_engine_state(self, state: State) -> None:
        mapping = {
            State.IDLE: ("idle", "Rapidfire idle"),
            State.PHYSICAL_BUTTON_HELD: ("armed", "Trigger held (delay)"),
            State.RAPIDFIRE_ACTIVE: ("rapidfire", "Rapidfire active"),
            State.STOPPING: ("stopping", "Stopping"),
        }
        name, detail = mapping.get(state, ("idle", ""))
        self.status(name, detail)
