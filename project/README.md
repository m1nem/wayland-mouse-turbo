# Wayland Mouse Turbo

Same-button mouse rapidfire for Linux/Wayland. Hold a mouse button (e.g.
`BTN_SIDE`) and the app spams that **same** button through a uinput virtual
mouse. Native Wayland, GNOME Mutter, no X11, no xdotool.

## How it works

1. Opens the selected physical mouse (`/dev/input/eventX`).
2. Grabs it with `EVIOCGRAB` so Mutter/libinput stop seeing the physical device.
3. Creates a uinput virtual mouse with the same capabilities.
4. Forwards all non-trigger events through the virtual device.
5. On trigger press, suppresses the original event and starts the rapidfire
   engine, which emits alternating press/release events for the **same button
   code** on the virtual device.
6. On trigger release, stops immediately and guarantees the virtual button is
   released.

uinput is a kernel-level input device, not a Wayland protocol injection, so it
works identically under X11 and Wayland.

## Run

```bash
wayland-mouse-turbo
```

Select your mouse, the trigger button, enable rapidfire, and adjust CPS.

## Permissions

The app does **not** run as root. It needs:

- read access to `/dev/input/event*`
- write access to `/dev/uinput`

Both are provided by the `input` group + the installed udev rule.

## Troubleshooting

- `Permission denied` on `/dev/uinput` → ensure `uinput` is loaded
  (`sudo modprobe uinput`) and you are in `input` (relogin).
- Device not listed → `sudo evtest` to confirm permissions.
- Do **not** run under Flatpak/Snap; those sandboxes block `/dev/uinput`.
- Stuck button after crash → the kernel auto-releases the grab when the process
  exits; if still stuck, unplug/replug the mouse.

## Config file

`~/.config/wayland-mouse-turbo/config.json`

## Headless systemd user service (optional)

```bash
mkdir -p ~/.config/systemd/user
cp "$HOME/.local/share/wayland-mouse-turbo/project/systemd/wayland-mouse-turbo.service" \
   ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now wayland-mouse-turbo.service
```
