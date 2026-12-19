"""GTK4 GUI for Wayland Mouse Turbo."""

from __future__ import annotations

import logging

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from .config import Config
from .constants import APP_ID, BUTTON_CODE_TO_NAME, TRIGGER_BUTTONS
from .device_manager import list_mouse_devices
from .worker import InputWorker

log = logging.getLogger(__name__)


class MainWindow(Gtk.ApplicationWindow):
    def __init__(self, application: Gtk.Application, config: Config) -> None:
        super().__init__(
            application=application,
            title="Wayland Mouse Turbo",
            default_width=520,
            default_height=560,
        )
        self._config = config
        self._devices = []
        self._worker: InputWorker | None = None
        self._updating_ui = False

        self._build_ui()
        self._load_config_into_ui()
        self._refresh_devices()
        self._restart_worker_if_needed()

    def _build_ui(self) -> None:
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        outer.set_margin_top(18)
        outer.set_margin_bottom(18)
        outer.set_margin_start(18)
        outer.set_margin_end(18)

        title = Gtk.Label(label="Mouse Turbo / Rapidfire")
        title.add_css_class("title-2")
        title.set_xalign(0)
        outer.append(title)

        subtitle = Gtk.Label(
            label="Grabs the selected mouse and spams the same button through uinput."
        )
        subtitle.add_css_class("dim-label")
        subtitle.set_xalign(0)
        subtitle.set_wrap(True)
        outer.append(subtitle)

        device_label = Gtk.Label(label="Mouse device")
        device_label.set_xalign(0)
        outer.append(device_label)

        device_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.device_dropdown = Gtk.DropDown.new_from_strings([])
        self.device_dropdown.set_hexpand(True)
        device_row.append(self.device_dropdown)
        refresh_button = Gtk.Button(label="Refresh")
        refresh_button.connect("clicked", self._on_refresh_clicked)
        device_row.append(refresh_button)
        outer.append(device_row)

        button_label = Gtk.Label(label="Trigger / output button")
        button_label.set_xalign(0)
        outer.append(button_label)

        self.button_dropdown = Gtk.DropDown.new_from_strings(
            [name for name, _ in TRIGGER_BUTTONS]
        )
        outer.append(self.button_dropdown)

        enable_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        enable_label = Gtk.Label(label="Enable rapidfire")
        enable_label.set_xalign(0)
        enable_label.set_hexpand(True)
        self.enable_switch = Gtk.Switch()
        self.enable_switch.connect("notify::active", self._on_enable_changed)
        enable_row.append(enable_label)
        enable_row.append(self.enable_switch)
        outer.append(enable_row)

        cps_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        cps_label = Gtk.Label(label="Clicks per second")
        cps_label.set_xalign(0)
        cps_label.set_hexpand(True)
        self.cps_spin = Gtk.SpinButton.new_with_range(5, 50, 1)
        self.cps_spin.set_numeric(True)
        self.cps_spin.connect("value-changed", self._on_settings_changed)
        cps_row.append(cps_label)
        cps_row.append(self.cps_spin)
        outer.append(cps_row)

        delay_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        delay_label = Gtk.Label(label="Start delay (ms)")
        delay_label.set_xalign(0)
        delay_label.set_hexpand(True)
        self.delay_spin = Gtk.SpinButton.new_with_range(0, 2000, 10)
        self.delay_spin.set_numeric(True)
        self.delay_spin.connect("value-changed", self._on_settings_changed)
        delay_row.append(delay_label)
        delay_row.append(self.delay_spin)
        outer.append(delay_row)

        pass_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        pass_label = Gtk.Label(label="Pass through original button when disabled")
        pass_label.set_xalign(0)
        pass_label.set_hexpand(True)
        pass_label.set_wrap(True)
        self.pass_switch = Gtk.Switch()
        self.pass_switch.connect("notify::active", self._on_settings_changed)
        pass_row.append(pass_label)
        pass_row.append(self.pass_switch)
        outer.append(pass_row)

        status_frame = Gtk.Frame()
        status_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        status_box.set_margin_top(10)
        status_box.set_margin_bottom(10)
        status_box.set_margin_start(10)
        status_box.set_margin_end(10)
        self.device_status_label = Gtk.Label(label="Device: —")
        self.device_status_label.set_xalign(0)
        self.engine_status_label = Gtk.Label(label="Rapidfire: —")
        self.engine_status_label.set_xalign(0)
        status_box.append(self.device_status_label)
        status_box.append(self.engine_status_label)
        status_frame.set_child(status_box)
        outer.append(status_frame)

        warning = Gtk.Label(
            label=(
                "The selected mouse is grabbed exclusively. If the app crashes, "
                "the kernel releases the grab automatically."
            )
        )
        warning.add_css_class("dim-label")
        warning.set_wrap(True)
        warning.set_xalign(0)
        outer.append(warning)

        self.set_child(outer)

    def _load_config_into_ui(self) -> None:
        self._updating_ui = True
        try:
            self.enable_switch.set_active(self._config.enabled)
            self.cps_spin.set_value(self._config.cps)
            self.delay_spin.set_value(self._config.delay_ms)
            self.pass_switch.set_active(self._config.pass_through_when_disabled)
            names = [name for name, _ in TRIGGER_BUTTONS]
            try:
                idx = names.index(BUTTON_CODE_TO_NAME[self._config.button_code])
            except (KeyError, ValueError):
                idx = 0
            self.button_dropdown.set_selected(idx)
        finally:
            self._updating_ui = False

    def _collect_config(self) -> Config:
        cfg = self._config.copy()
        cfg.enabled = self.enable_switch.get_active()
        cfg.cps = int(self.cps_spin.get_value())
        cfg.delay_ms = int(self.delay_spin.get_value())
        cfg.pass_through_when_disabled = self.pass_switch.get_active()

        idx = self.button_dropdown.get_selected()
        if 0 <= idx < len(TRIGGER_BUTTONS):
            cfg.button_code = TRIGGER_BUTTONS[idx][1]

        dev_idx = self.device_dropdown.get_selected()
        if 0 <= dev_idx < len(self._devices):
            dev = self._devices[dev_idx]
            cfg.device_path = dev.path
            cfg.device_name = dev.name
            cfg.device_phys = dev.phys
            cfg.device_uniq = dev.uniq
        cfg.clamp()
        return cfg

    def _refresh_devices(self) -> None:
        old_identity = (
            self._config.device_uniq,
            self._config.device_phys,
            self._config.device_name,
            self._config.device_path,
        )
        self._devices = list_mouse_devices()
        labels = [d.display_name for d in self._devices] or ["No mice found"]
        self.device_dropdown.set_model(Gtk.StringList.new(labels))

        if not self._devices:
            self.device_dropdown.set_selected(0)
            self.device_status_label.set_text("Device: none found")
            return

        selected = 0
        uniq, phys, name, path = old_identity
        for i, dev in enumerate(self._devices):
            if uniq and dev.uniq == uniq:
                selected = i
                break
            if phys and dev.phys == phys:
                selected = i
                break
            if name and dev.name == name:
                selected = i
                break
            if path and dev.path == path:
                selected = i
                break
        self.device_dropdown.set_selected(selected)
        dev = self._devices[selected]
        self._config.device_path = dev.path
        self._config.device_name = dev.name
        self._config.device_phys = dev.phys
        self._config.device_uniq = dev.uniq

    def _on_refresh_clicked(self, _button: Gtk.Button) -> None:
        self._refresh_devices()
        self._on_settings_changed()

    def _on_enable_changed(self, _switch: Gtk.Switch, _pspec: object) -> None:
        if not self._updating_ui:
            self._on_settings_changed()

    def _on_settings_changed(self, *_args: object) -> None:
        if self._updating_ui:
            return
        self._config = self._collect_config()
        try:
            self._config.save()
        except OSError:
            log.exception("Could not save config")
        self._restart_worker_if_needed()

    def _should_run_worker(self, cfg: Config) -> bool:
        return cfg.enabled or not cfg.pass_through_when_disabled

    def _restart_worker_if_needed(self) -> None:
        should_run = self._should_run_worker(self._config)

        if self._worker is not None:
            self._worker.stop()
            self._worker.join(timeout=2.0)
            self._worker = None

        if should_run:
            self._worker = InputWorker(self._config, self._status_callback)
            self._worker.start()
        else:
            self._set_device_status("idle", "Not grabbing device")
            self._set_engine_status("idle", "Rapidfire disabled")

    def _status_callback(self, state: str, detail: str) -> None:
        GLib.idle_add(self._apply_status, state, detail)

    def _apply_status(self, state: str, detail: str) -> bool:
        if state == "connected":
            self._set_device_status("connected", f"Device: {detail}")
        elif state == "disconnected":
            self._set_device_status("disconnected", f"Device: {detail}")
        elif state == "stopped":
            self._set_device_status("idle", "Device: stopped")
        elif state == "error":
            self._set_device_status("error", f"Device: {detail}")

        if state == "rapidfire":
            self._set_engine_status("rapidfire", "Rapidfire: ACTIVE")
        elif state == "armed":
            self._set_engine_status("armed", "Rapidfire: waiting for delay")
        elif state in ("idle", "stopping"):
            self._set_engine_status("idle", "Rapidfire: idle")
        return GLib.SOURCE_REMOVE

    def _set_device_status(self, css: str, text: str) -> None:
        self.device_status_label.set_text(text)
        self._set_status_class(self.device_status_label, css)

    def _set_engine_status(self, css: str, text: str) -> None:
        self.engine_status_label.set_text(text)
        self._set_status_class(self.engine_status_label, css)

    @staticmethod
    def _set_status_class(label: Gtk.Label, css: str) -> None:
        for cls in ("status-ok", "status-warn", "status-error", "status-idle"):
            label.remove_css_class(cls)
        mapping = {
            "connected": "status-ok",
            "rapidfire": "status-warn",
            "armed": "status-warn",
            "disconnected": "status-error",
            "error": "status-error",
            "idle": "status-idle",
        }
        label.add_css_class(mapping.get(css, "status-idle"))

    def shutdown(self) -> None:
        self._config = self._collect_config()
        try:
            self._config.save()
        except OSError:
            log.exception("Could not save config on shutdown")
        if self._worker is not None:
            self._worker.stop()
            self._worker.join(timeout=2.0)
            self._worker = None


class TurboApplication(Gtk.Application):
    def __init__(self, config: Config) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.DEFAULT_FLAGS,
        )
        self._config = config
        self._window: MainWindow | None = None

    def do_activate(self) -> None:
        if self._window is None:
            self._window = MainWindow(self, self._config)
            self._window.connect("close-request", self._on_close)
        self._window.present()

    def _on_close(self, window: MainWindow, *_args: object) -> bool:
        window.shutdown()
        return False
