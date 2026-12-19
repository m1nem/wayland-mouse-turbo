# Wayland Mouse Turbo

Same-button mouse rapidfire (turbo clicker) for Wayland compositors, built on Linux `evdev` and `uinput` with a lightweight GTK4 interface and optional headless mode.

Instead of relying on X11 automation tools that break under Wayland, it exclusively grabs the selected physical mouse, forwards all events to a cloned `uinput` virtual device, and synthesizes press/release cycles for a single chosen trigger button while held.

## Features

- **Wayland-native input pipeline** using `evdev` + `uinput` (works across Sway, Hyprland, GNOME, KDE Plasma, etc.)
- **Feedback-loop protection** — skips its own virtual device and any `BUS_VIRTUAL` devices during enumeration
- **Identity-based device matching** — resolves the mouse in order: `uniq` → `phys` → `name` → `/dev/input/eventX`
- **Configurable trigger/output button**: `BTN_SIDE`, `BTN_EXTRA`, `BTN_LEFT`, `BTN_RIGHT`, `BTN_MIDDLE` (plus `BTN_FORWARD` / `BTN_BACK` when available)
- **Precision rapidfire engine** with decision locking so no press fires after physical release and tracked buttons are released on teardown
- **Pass-through mode** when disabled (does not grab the mouse while disabled and pass-through is enabled)
- **GTK4 GUI** and **`--headless` CLI mode**

## Requirements

- Linux kernel with `uinput` support (`/dev/uinput`)
- Python **3.10+** (with `venv`)
- `python-evdev`
- GTK4 + GObject Introspection + PyGObject (`gi`)
- Read/write access to `/dev/input/event*` and `/dev/uinput` (typically via the `input` group and a udev rule)

> **Security note:** Membership in the `input` group grants read access to raw kernel input devices (including keyboards). Only enable it for trusted local users.

## Quick Install

Make the script executable and run it as your **regular user** (do not run with `sudo`; it elevates only when installing system packages or udev rules):

```bash
chmod +x install.sh
./install.sh
```

What `install.sh` does:

1. Detects your distribution family from `/etc/os-release` (Arch/Artix/Manjaro/CachyOS/EndeavourOS, Gentoo, Debian/Ubuntu/Mint/Pop!_OS, Fedora/RHEL/CentOS/Rocky/AlmaLinux, openSUSE, Void, Alpine, Solus; prints a hint on NixOS) and installs required system packages.
2. Copies the app to `~/.local/share/wayland-mouse-turbo/` and creates a `venv` with `--system-site-packages` (falling back to `pip install -r requirements.txt` if `evdev` is absent).
3. Installs the executable launcher to `~/.local/bin/wayland-mouse-turbo`.
4. Creates `~/.local/share/applications/io.github.wayland_mouse_turbo.desktop` so it appears in your app launcher.
5. Installs `/etc/udev/rules.d/99-wayland-mouse-turbo.rules`, enables `uinput` autoloading (`/etc/modules-load.d/wayland-mouse-turbo-uinput.conf`), reloads udev rules, and adds your user to the `input` group.

> If you were newly added to the `input` group, **log out and back in** (or reboot) before launching the app.

### Installer Options

```bash
./install.sh --skip-deps   # Skip distro package manager step
./install.sh --no-udev     # Skip udev rule, uinput module and 'input' group setup
./install.sh --with-dev    # Also install pytest (requirements-dev.txt)
./install.sh --help        # Show all options
```

> **Gentoo note:** Make sure the `introspection` USE flag is enabled for `gui-libs/gtk:4`.

### Manual Virtualenv Setup

```bash
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -r requirements.txt
PYTHONPATH=src python -m wayland_mouse_turbo
```

## Usage

Launch **Wayland Mouse Turbo** from your application menu, or run from a terminal:

```bash
wayland-mouse-turbo              # Launch GTK4 GUI
wayland-mouse-turbo --headless   # Run worker without GUI (uses saved config)
wayland-mouse-turbo --verbose    # Enable debug logging
```

Make sure `~/.local/bin` is in your `PATH` (for example in `~/.bashrc` or `~/.zshrc`):

```bash
export PATH="$HOME/.local/bin:$PATH"
```

### Optional Headless User Service (`systemd`, `dinit`, `runit`, `s6`)

Configure your mouse in the GUI first, then install and enable the headless background service automatically for your init system:

```bash
./install.sh --service
```

You can also force a specific init system or custom scandir (`runit` / `s6`):

```bash
./install.sh --service --init dinit
./install.sh --service --init runit --service-dir ~/.local/service
./install.sh --service --init s6    --service-dir ~/.config/s6/service
```

#### Manual setup & control

- **systemd** (`~/.config/systemd/user/wayland-mouse-turbo.service`):
  ```bash
  mkdir -p ~/.config/systemd/user
  cp systemd/wayland-mouse-turbo.service ~/.config/systemd/user/
  systemctl --user daemon-reload
  systemctl --user enable --now wayland-mouse-turbo.service
  ```
- **dinit / `dinitctl`** (`~/.config/dinit.d/wayland-mouse-turbo`):
  ```bash
  mkdir -p ~/.config/dinit.d
  cp dinit/wayland-mouse-turbo ~/.config/dinit.d/
  dinitctl --user enable wayland-mouse-turbo
  dinitctl --user start wayland-mouse-turbo
  ```
  *(Status / stop / remove: `dinitctl --user {status|stop|disable} wayland-mouse-turbo`.)*
- **runit** (`~/.config/runit/sv/wayland-mouse-turbo` → `$SVDIR`, default `~/.local/service`): ```bash mkdir -p ~/.config/runit/sv ~/.local/service cp -r runit/wayland-mouse-turbo ~/.config/runit/sv/ ln -s ~/.config/runit/sv/wayland-mouse-turbo ~/.local/service/ # Ensure `runsvdir -P ~/.local/service &` runs in your session startup SVDIR=~/.local/service sv status wayland-mouse-turbo ``` - **s6** (`~/.config/s6/sv/wayland-mouse-turbo` → `$S6_SCANDIR`, default `~/.config/s6/service`):
  ```bash
  mkdir -p ~/.config/s6/sv ~/.config/s6/service
  cp -r s6/wayland-mouse-turbo ~/.config/s6/sv/
  ln -s ~/.config/s6/sv/wayland-mouse-turbo ~/.config/s6/service/
  # Ensure `s6-svscan ~/.config/s6/service &` runs in your session startup
  s6-svscanctl -a ~/.config/s6/service
  s6-svstat ~/.config/s6/service/wayland-mouse-turbo
  ```
  *(The installer also writes `type` = `longrun`, so the service directory can be reused in `s6-rc` user trees if desired.)*

## Configuration

Settings are saved automatically to:

```text
${XDG_CONFIG_HOME:-~/.config}/wayland-mouse-turbo/config.json
```

Default fields and limits:

| Key | Default | Range / Notes |
| --- | --- | --- |
| `device_path` | `""` | Last known `/dev/input/eventX` path |
| `device_name` | `""` | Device name fallback |
| `device_phys` | `""` | Physical topology identifier |
| `device_uniq` | `""` | Unique device ID (highest match priority) |
| `button_code` | `BTN_SIDE` (`int`) | Linux `evdev` key code for trigger and output |
| `enabled` | `false` | Enables rapidfire engine |
| `cps` | `15` | Clamped to `5–50` clicks per second |
| `delay_ms` | `0` | Delay before rapidfire starts (`0–2000` ms in GUI, clamped `0–5000` ms in config) |
| `pass_through_when_disabled` | `true` | Pass button through (and skip device grab) when disabled |
| `press_duty` | `0.30` | Fraction of cycle button stays pressed (`0.05–0.95`, JSON-only) |

## Uninstall

Remove the launcher, `.desktop` entry, and application files (`~/.local/share/wayland-mouse-turbo/`):

```bash
./install.sh remove
```

To also remove your saved configuration (`~/.config/wayland-mouse-turbo/`) and the system `udev` / `modules-load.d` files installed by the script:

```bash
./install.sh remove --purge
```

*(System packages and `input` group membership are intentionally left untouched.)*

## Running Tests

```bash
pip install -r requirements-dev.txt
PYTHONPATH=src pytest
```

## Troubleshooting

- **Permission denied on `/dev/input/event*` or `/dev/uinput`**: Verify `uinput` is loaded (`lsmod | grep uinput` or check `/dev/uinput` exists), verify `/etc/udev/rules.d/99-wayland-mouse-turbo.rules` is installed, and confirm `groups` includes `input` (re-login after adding).
- **Could not grab device**: Another instance of `wayland-mouse-turbo` or another remapper (e.g. `keyd`, `input-remapper`) may already hold an exclusive grab. If the app crashes, the Linux kernel releases the grab automatically.
- **GUI fails with `Gtk` / `gi` import error**: Ensure GTK4 and GObject Introspection bindings are installed for your Python version.
