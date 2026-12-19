#!/usr/bin/env bash
set -euo pipefail

APP_NAME="wayland-mouse-turbo"
APP_ID="io.github.wayland_mouse_turbo"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

XDG_DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
XDG_CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"

BIN_DIR="$HOME/.local/bin"
BIN_PATH="$BIN_DIR/$APP_NAME"
APP_DIR="$XDG_DATA_HOME/$APP_NAME"
VENV_DIR="$APP_DIR/venv"
DESKTOP_DIR="$XDG_DATA_HOME/applications"
DESKTOP_PATH="$DESKTOP_DIR/${APP_ID}.desktop"
CONFIG_DIR="$XDG_CONFIG_HOME/$APP_NAME"

SYSTEMD_USER_DIR="$XDG_CONFIG_HOME/systemd/user"
SYSTEMD_SVC_FILE="$SYSTEMD_USER_DIR/${APP_NAME}.service"

DINIT_USER_DIR="$XDG_CONFIG_HOME/dinit.d"
DINIT_SVC_FILE="$DINIT_USER_DIR/$APP_NAME"
DINIT_BOOT_LINK="$DINIT_USER_DIR/boot.d/$APP_NAME"

RUNIT_SV_DIR="$XDG_CONFIG_HOME/runit/sv/$APP_NAME"
S6_SV_DIR="$XDG_CONFIG_HOME/s6/sv/$APP_NAME"

UDEV_SRC="$SCRIPT_DIR/udev/99-${APP_NAME}.rules"
UDEV_DEST="/etc/udev/rules.d/99-${APP_NAME}.rules"
MODULES_LOAD_DEST="/etc/modules-load.d/${APP_NAME}-uinput.conf"

ACTION="install"
SKIP_DEPS=0
NO_UDEV=0
WITH_DEV=0
INSTALL_SERVICE=0
INIT_SYSTEM="auto"
SERVICE_DIR_OVERRIDE=""
PURGE=0

info() { printf '\033[1;34m[INFO]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[WARN]\033[0m %s\n' "$*" >&2; }
err()  { printf '\033[1;31m[ERROR]\033[0m %s\n' "$*" >&2; }

usage() {
    cat <<EOF
Usage: $(basename "$0") [COMMAND] [OPTIONS]

Commands:
  install             Install $APP_NAME for the current user (default)
  remove, uninstall   Remove launcher, .desktop entry, services and app files

Options:
  --skip-deps         Skip installing system packages
  --no-udev           Skip udev rule, uinput module setup and 'input' group
  --with-dev          Also install development dependencies (requirements-dev.txt)
  --service           Install and enable headless user service (systemd/dinit/runit/s6)
  --init SYSTEM       Init system: auto, systemd, dinit, runit, s6, none (default: auto)
  --service-dir DIR   Override user service scandir for runit / s6
  --purge             With 'remove': also delete user config and system udev rules
  -h, --help          Show this help message
EOF
}

parse_args() {
    while [[ $# -gt 0 ]]; do
        case "$1" in
            install)
                ACTION="install"
                ;;
            remove|--remove|uninstall|--uninstall)
                ACTION="remove"
                ;;
            --skip-deps)
                SKIP_DEPS=1
                ;;
            --no-udev)
                NO_UDEV=1
                ;;
            --with-dev)
                WITH_DEV=1
                ;;
            --service)
                INSTALL_SERVICE=1
                ;;
            --init)
                if [[ $# -lt 2 ]]; then
                    err "Missing value for --init"
                    exit 1
                fi
                INIT_SYSTEM="$2"
                case "$INIT_SYSTEM" in
                    auto|systemd|dinit|runit|s6|none) ;;
                    *)
                        err "Unsupported init system: $INIT_SYSTEM (expected: auto, systemd, dinit, runit, s6, none)"
                        exit 1
                        ;;
                esac
                shift
                ;;
            --service-dir)
                if [[ $# -lt 2 ]]; then
                    err "Missing value for --service-dir"
                    exit 1
                fi
                SERVICE_DIR_OVERRIDE="$2"
                shift
                ;;
            --purge)
                PURGE=1
                ;;
            -h|--help)
                usage
                exit 0
                ;;
            *)
                err "Unknown argument: $1"
                usage
                exit 1
                ;;
        esac
        shift
    done
}

require_non_root() {
    if [[ "${EUID}" -eq 0 ]]; then
        err "Do not run this script directly as root (e.g. sudo ./install.sh)."
        err "Run it as your normal user so files install into ~/.local/bin."
        err "Privilege escalation will be requested only for system packages/udev."
        exit 1
    fi
}

run_root() {
    if command -v sudo >/dev/null 2>&1; then
        sudo "$@"
    elif command -v doas >/dev/null 2>&1; then
        doas "$@"
    elif command -v pkexec >/dev/null 2>&1; then
        pkexec "$@"
    else
        err "No sudo, doas, or pkexec found. Run manually as root: $*"
        return 1
    fi
}

detect_distro_family() {
    local id="" id_like="" tokens=""
    if [[ -r /etc/os-release ]]; then
        id="$(. /etc/os-release && printf '%s' "${ID:-}" | tr '[:upper:]' '[:lower:]')"
        id_like="$(. /etc/os-release && printf '%s' "${ID_LIKE:-}" | tr '[:upper:]' '[:lower:]')"
    fi
    tokens=" $id $id_like "

    case "$tokens" in
        *" arch "*|*" artix "*|*" manjaro "*|*" endeavouros "*|*" cachyos "*|*" garuda "*|*" arcolinux "*|*" blackarch "*|*" steamos "*)
            echo "arch" ;;
        *" gentoo "*|*" funtoo "*|*" calculate "*|*" redcore "*|*" sabayon "*)
            echo "gentoo" ;;
        *" ubuntu "*|*" debian "*|*" linuxmint "*|*" pop "*|*" elementary "*|*" zorin "*|*" kali "*|*" raspbian "*|*" mx "*|*" parrot "*|*" devuan "*|*" antix "*)
            echo "debian" ;;
        *" fedora "*|*" rhel "*|*" centos "*|*" rocky "*|*" almalinux "*|*" nobara "*|*" bazzite "*|*" ol "*|*" oracle "*|*" eurolinux "*|*" scientific "*)
            echo "redhat" ;;
        *" opensuse "*|*" opensuse-tumbleweed "*|*" opensuse-leap "*|*" suse "*|*" sles "*)
            echo "suse" ;;
        *" void "*)
            echo "void" ;;
        *" alpine "*)
            echo "alpine" ;;
        *" solus "*)
            echo "solus" ;;
        *" nixos "*)
            echo "nixos" ;;
        *)
            if command -v pacman >/dev/null 2>&1; then echo "arch"
            elif command -v emerge >/dev/null 2>&1; then echo "gentoo"
            elif command -v apt-get >/dev/null 2>&1; then echo "debian"
            elif command -v dnf >/dev/null 2>&1 || command -v yum >/dev/null 2>&1; then echo "redhat"
            elif command -v zypper >/dev/null 2>&1; then echo "suse"
            elif command -v xbps-install >/dev/null 2>&1; then echo "void"
            elif command -v apk >/dev/null 2>&1; then echo "alpine"
            elif command -v eopkg >/dev/null 2>&1; then echo "solus"
            else echo "unknown"
            fi
            ;;
    esac
}

detect_init_system() {
    if [[ "$INIT_SYSTEM" != "auto" ]]; then
        echo "$INIT_SYSTEM"
        return
    fi

    local pid1=""
    if [[ -r /proc/1/comm ]]; then
        pid1="$(cat /proc/1/comm 2>/dev/null || true)"
    fi

    # 1. Aktywne demony/sesje użytkownika
    if command -v dinitctl >/dev/null 2>&1; then
        if [[ -n "${DINIT_CS_FD:-}" || -S "${XDG_RUNTIME_DIR:-/run/user/$UID}/dinitctl" || -S "$HOME/.local/state/dinitctl" ]]; then
            echo "dinit"
            return
        fi
    fi
    if command -v s6-svc >/dev/null 2>&1 && pgrep -u "$UID" -x s6-svscan >/dev/null 2>&1; then
        echo "s6"
        return
    fi
    if command -v sv >/dev/null 2>&1 && pgrep -u "$UID" -x runsvdir >/dev/null 2>&1; then
        echo "runit"
        return
    fi
    if [[ -d /run/systemd/system ]] && command -v systemctl >/dev/null 2>&1; then
        echo "systemd"
        return
    fi

    # 2. PID 1
    case "$pid1" in
        systemd)
            if command -v systemctl >/dev/null 2>&1; then echo "systemd"; return; fi ;;
        dinit)
            if command -v dinitctl >/dev/null 2>&1; then echo "dinit"; return; fi ;;
        s6-svscan|s6-*)
            if command -v s6-svc >/dev/null 2>&1; then echo "s6"; return; fi ;;
        runit)
            if command -v sv >/dev/null 2>&1; then echo "runit"; return; fi ;;
    esac

    # 3. Fallback na dostępne narzędzia CLI
    if command -v dinitctl >/dev/null 2>&1; then echo "dinit"
    elif command -v s6-svc >/dev/null 2>&1; then echo "s6"
    elif command -v sv >/dev/null 2>&1; then echo "runit"
    else echo "unknown"
    fi
}

detect_runit_scandir() {
    if [[ -n "$SERVICE_DIR_OVERRIDE" ]]; then
        echo "$SERVICE_DIR_OVERRIDE"
        return
    fi
    if [[ -n "${SVDIR:-}" ]]; then
        echo "$SVDIR"
        return
    fi
    local d
    for d in "$HOME/.local/service" "$HOME/service" "$HOME/.service" "$XDG_CONFIG_HOME/runit/service"; do
        if [[ -d "$d" ]]; then
            echo "$d"
            return
        fi
    done
    echo "$HOME/.local/service"
}

detect_s6_scandir() {
    if [[ -n "$SERVICE_DIR_OVERRIDE" ]]; then
        echo "$SERVICE_DIR_OVERRIDE"
        return
    fi
    if [[ -n "${S6_SCANDIR:-}" ]]; then
        echo "$S6_SCANDIR"
        return
    fi
    local d
    for d in "$XDG_CONFIG_HOME/s6/service" "$HOME/.local/share/s6/service" "$HOME/.s6/service" "$HOME/.s6/scandir"; do
        if [[ -d "$d" ]]; then
            echo "$d"
            return
        fi
    done
    echo "$XDG_CONFIG_HOME/s6/service"
}

install_system_deps() {
    local family
    family="$(detect_distro_family)"
    info "Detected distro family: $family"

    case "$family" in
        arch)
            run_root pacman -S --needed --noconfirm \
                python python-pip python-gobject python-evdev gtk4 desktop-file-utils
            ;;
        gentoo)
            info "Installing packages via emerge (ensure 'introspection' USE flag is enabled for gui-libs/gtk:4)."
            run_root emerge --ask=n --noreplace \
                dev-lang/python dev-python/pip dev-python/pygobject dev-python/evdev \
                gui-libs/gtk:4 dev-util/desktop-file-utils
            ;;
        debian)
            run_root apt-get update
            run_root env DEBIAN_FRONTEND=noninteractive apt-get install -y \
                python3 python3-venv python3-pip python3-gi python3-gi-cairo \
                python3-evdev gir1.2-gtk-4.0 libgtk-4-1 desktop-file-utils
            ;;
        redhat)
            local pkgmgr="dnf"
            command -v dnf >/dev/null 2>&1 || pkgmgr="yum"
            if ! run_root "$pkgmgr" install -y \
                python3 python3-pip python3-gobject python3-evdev gtk4 desktop-file-utils; then
                warn "python3-evdev unavailable in enabled repos (common on RHEL/Rocky/Alma without EPEL)."
                warn "Installing core deps + build tools so pip can build evdev."
                run_root "$pkgmgr" install -y \
                    python3 python3-pip python3-gobject gtk4 desktop-file-utils \
                    gcc python3-devel kernel-headers
            fi
            ;;
        suse)
            if ! run_root zypper --non-interactive install \
                python3 python3-pip python3-gobject python3-gobject-cairo \
                python3-evdev typelib-1_0-Gtk-4_0 libgtk-4-1 desktop-file-utils; then
                warn "python3-evdev may differ by version; installing core deps + build tools."
                run_root zypper --non-interactive install \
                    python3 python3-pip python3-gobject python3-gobject-cairo \
                    typelib-1_0-Gtk-4_0 libgtk-4-1 desktop-file-utils \
                    gcc python3-devel kernel-default-devel
            fi
            ;;
        void)
            run_root xbps-install -Sy \
                python3 python3-pip python3-gobject python3-evdev gtk4 desktop-file-utils
            ;;
        alpine)
            run_root apk add \
                python3 py3-pip py3-gobject3 py3-evdev gtk4.0 desktop-file-utils
            ;;
        solus)
            run_root eopkg install -y \
                python3 pip python3-gobject gtk4 desktop-file-utils gcc linux-current-headers || true
            ;;
        nixos)
            warn "NixOS detected: skipping imperative package install."
            warn "Provide python3, python3Packages.pygobject3, python3Packages.evdev, gtk4, gobject-introspection via nix-shell/flake."
            ;;
        *)
            warn "Unknown distribution. Please install manually:"
            warn "  Python >= 3.10, venv, pip, GTK4 + GObject Introspection, PyGObject, python-evdev"
            ;;
    esac
}

check_python() {
    if ! command -v python3 >/dev/null 2>&1; then
        err "python3 not found."
        exit 1
    fi
    if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
        err "Python 3.10 or newer is required (found: $(python3 --version))."
        exit 1
    fi
}

install_app_files() {
    local src_pkg="$SCRIPT_DIR/src/wayland_mouse_turbo"
    if [[ ! -d "$src_pkg" ]]; then
        err "Source package not found at: $src_pkg"
        exit 1
    fi

    info "Installing application files to $APP_DIR"
    mkdir -p "$APP_DIR/src"
    rm -rf "$APP_DIR/src/wayland_mouse_turbo"
    cp -r "$src_pkg" "$APP_DIR/src/wayland_mouse_turbo"
    find "$APP_DIR/src" -type d -name '__pycache__' -exec rm -rf {} + 2>/dev/null || true

    for extra in pyproject.toml requirements.txt requirements-dev.txt; do
        if [[ -f "$SCRIPT_DIR/$extra" ]]; then
            cp "$SCRIPT_DIR/$extra" "$APP_DIR/$extra"
        fi
    done
}

setup_venv() {
    if [[ ! -x "$VENV_DIR/bin/python" ]]; then
        info "Creating virtual environment (--system-site-packages) at $VENV_DIR"
        python3 -m venv --system-site-packages "$VENV_DIR"
    fi

    if ! "$VENV_DIR/bin/python" -c "import evdev" >/dev/null 2>&1; then
        info "evdev not found in system packages; installing via pip..."
        if [[ -x "$VENV_DIR/bin/pip" ]]; then
            if [[ -f "$SCRIPT_DIR/requirements.txt" ]]; then
                "$VENV_DIR/bin/pip" install -r "$SCRIPT_DIR/requirements.txt"
            else
                "$VENV_DIR/bin/pip" install "evdev>=1.6.0"
            fi
        else
            err "pip is missing inside $VENV_DIR and system python-evdev is not installed."
            exit 1
        fi
    else
        info "evdev already available."
    fi

    if ! "$VENV_DIR/bin/python" -c "import gi; gi.require_version('Gtk', '4.0'); from gi.repository import Gtk" >/dev/null 2>&1; then
        warn "GTK4 / PyGObject check failed!"
        warn "GUI mode will not start until GTK4 and PyGObject introspection bindings are installed."
    else
        info "GTK4 / PyGObject bindings verified."
    fi

    if [[ "$WITH_DEV" -eq 1 && -f "$SCRIPT_DIR/requirements-dev.txt" ]]; then
        info "Installing development dependencies (pytest)..."
        if [[ -x "$VENV_DIR/bin/pip" ]]; then
            "$VENV_DIR/bin/pip" install -r "$SCRIPT_DIR/requirements-dev.txt"
        else
            warn "pip unavailable in venv; skipped requirements-dev.txt."
        fi
    fi
}

create_launcher() {
    info "Creating launcher at $BIN_PATH"
    mkdir -p "$BIN_DIR"
    cat > "$BIN_PATH" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/wayland-mouse-turbo"
export PYTHONPATH="$APP_DIR/src${PYTHONPATH:+:$PYTHONPATH}"
exec "$APP_DIR/venv/bin/python" -m wayland_mouse_turbo "$@"
EOF
    chmod 755 "$BIN_PATH"
}

create_desktop_entry() {
    info "Creating desktop entry at $DESKTOP_PATH"
    mkdir -p "$DESKTOP_DIR"
    cat > "$DESKTOP_PATH" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=Wayland Mouse Turbo
Comment=Same-button mouse rapidfire via evdev/uinput
Exec="$BIN_PATH"
Icon=input-mouse
Terminal=false
Categories=Utility;HardwareSettings;
StartupNotify=true
StartupWMClass=${APP_ID}
EOF
    chmod 644 "$DESKTOP_PATH"

    if command -v desktop-file-validate >/dev/null 2>&1; then
        desktop-file-validate "$DESKTOP_PATH" || warn "desktop-file-validate reported a warning."
    fi
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database "$DESKTOP_DIR" >/dev/null 2>&1 || true
    fi
}

install_systemd_service() {
    info "Installing systemd user service at $SYSTEMD_SVC_FILE"
    mkdir -p "$SYSTEMD_USER_DIR"
    cat > "$SYSTEMD_SVC_FILE" <<EOF
[Unit]
Description=Wayland Mouse Turbo (headless rapidfire worker)
After=graphical-session.target

[Service]
Type=simple
ExecStart="$BIN_PATH" --headless
Restart=on-failure
RestartSec=2

[Install]
WantedBy=default.target
EOF
    chmod 644 "$SYSTEMD_SVC_FILE"

    if command -v systemctl >/dev/null 2>&1 && [[ -d /run/systemd/system ]]; then
        systemctl --user daemon-reload || warn "systemctl --user daemon-reload failed."
        systemctl --user enable --now "${APP_NAME}.service" || warn "Could not start ${APP_NAME}.service right now."
    else
        warn "systemd user session is not active; enable later with: systemctl --user enable --now ${APP_NAME}.service"
    fi
}

install_dinit_service() {
    local dinit_cmd="$BIN_PATH --headless"
    if [[ "$BIN_PATH" == *" "* ]]; then
        dinit_cmd="\"$BIN_PATH\" --headless"
    fi

    info "Installing dinit user service at $DINIT_SVC_FILE"
    mkdir -p "$DINIT_USER_DIR"
    cat > "$DINIT_SVC_FILE" <<EOF
type            = process
command         = $dinit_cmd
smooth-recovery = true
restart         = true
EOF
    chmod 644 "$DINIT_SVC_FILE"

    if command -v dinitctl >/dev/null 2>&1 && dinitctl --user list >/dev/null 2>&1; then
        dinitctl --user enable "$APP_NAME" || warn "dinitctl --user enable $APP_NAME failed."
        dinitctl --user start "$APP_NAME" || warn "dinitctl --user start $APP_NAME failed."
    else
        mkdir -p "$DINIT_USER_DIR/boot.d"
        ln -sfn "../$APP_NAME" "$DINIT_BOOT_LINK"
        warn "User dinit instance is not reachable right now."
        warn "Linked into $DINIT_BOOT_LINK so it starts on your next user dinit session."
        warn "Manage manually with: dinitctl --user {start|stop|status|disable} $APP_NAME"
    fi
}

install_runit_service() {
    local scandir
    scandir="$(detect_runit_scandir)"

    info "Installing runit user service at $RUNIT_SV_DIR"
    mkdir -p "$RUNIT_SV_DIR"
    cat > "$RUNIT_SV_DIR/run" <<EOF
#!/bin/sh
exec 2>&1
exec "$BIN_PATH" --headless
EOF
    chmod 755 "$RUNIT_SV_DIR/run"

    mkdir -p "$scandir"
    ln -sfn "$RUNIT_SV_DIR" "$scandir/$APP_NAME"
    info "Linked into runit scandir: $scandir/$APP_NAME"

    if pgrep -u "$UID" -x runsvdir >/dev/null 2>&1; then
        info "User runsvdir detected; it will pick up the service within a few seconds."
        info "Check status with: SVDIR=\"$scandir\" sv status $APP_NAME"
    else
        warn "No user runsvdir process detected for '$USER'."
        warn "Add to your session startup: runsvdir -P \"$scandir\" &"
        warn "Manage with: SVDIR=\"$scandir\" sv {up|down|restart|status} $APP_NAME"
    fi
}

install_s6_service() {
    local scandir
    scandir="$(detect_s6_scandir)"

    info "Installing s6 user service at $S6_SV_DIR"
    mkdir -p "$S6_SV_DIR"
    cat > "$S6_SV_DIR/run" <<EOF
#!/bin/sh
exec 2>&1
exec "$BIN_PATH" --headless
EOF
    chmod 755 "$S6_SV_DIR/run"
    printf '%s\n' 'longrun' > "$S6_SV_DIR/type"

    mkdir -p "$scandir"
    ln -sfn "$S6_SV_DIR" "$scandir/$APP_NAME"
    info "Linked into s6 scandir: $scandir/$APP_NAME"

    if command -v s6-svscanctl >/dev/null 2>&1 && [[ -d "$scandir/.s6-svscan" ]]; then
        s6-svscanctl -a "$scandir" || warn "s6-svscanctl -a $scandir failed."
        info "Triggered s6-svscan rescan. Check status with: s6-svstat \"$scandir/$APP_NAME\""
    else
        warn "No active s6-svscan detected at $scandir."
        warn "Add to your session startup: s6-svscan \"$scandir\" &"
        warn "Manage with: s6-svc {-u|-d|-r} \"$scandir/$APP_NAME\" and s6-svstat \"$scandir/$APP_NAME\""
    fi
}

install_user_service() {
    local init
    init="$(detect_init_system)"
    info "Detected init system: $init"

    case "$init" in
        systemd) install_systemd_service ;;
        dinit)   install_dinit_service ;;
        runit)   install_runit_service ;;
        s6)      install_s6_service ;;
        none)    info "Skipping service setup (--init none)." ;;
        *)
            warn "Could not detect a supported init system (systemd/dinit/runit/s6)."
            warn "Re-run with --init <systemd|dinit|runit|s6> or run '$APP_NAME --headless' manually."
            ;;
    esac
}

remove_user_services() {
    # 1. systemd
    if command -v systemctl >/dev/null 2>&1 && [[ -d /run/systemd/system ]]; then
        if systemctl --user is-active --quiet "${APP_NAME}.service" 2>/dev/null; then
            info "Stopping systemd user service..."
            systemctl --user stop "${APP_NAME}.service" || true
        fi
        if systemctl --user is-enabled --quiet "${APP_NAME}.service" 2>/dev/null; then
            info "Disabling systemd user service..."
            systemctl --user disable "${APP_NAME}.service" || true
        fi
    fi
    if [[ -f "$SYSTEMD_SVC_FILE" || -L "$SYSTEMD_SVC_FILE" ]]; then
        rm -f "$SYSTEMD_SVC_FILE"
        if command -v systemctl >/dev/null 2>&1 && [[ -d /run/systemd/system ]]; then
            systemctl --user daemon-reload || true
        fi
    fi

    # 2. dinit (dinitctl)
    if command -v dinitctl >/dev/null 2>&1 && dinitctl --user list >/dev/null 2>&1; then
        dinitctl --user stop "$APP_NAME" >/dev/null 2>&1 || true
        dinitctl --user disable "$APP_NAME" >/dev/null 2>&1 || true
    fi
    if [[ -L "$DINIT_BOOT_LINK" || -f "$DINIT_BOOT_LINK" ]]; then
        info "Removing dinit boot link: $DINIT_BOOT_LINK"
        rm -f "$DINIT_BOOT_LINK"
    fi
    if [[ -f "$DINIT_SVC_FILE" || -L "$DINIT_SVC_FILE" ]]; then
        info "Removing dinit service file: $DINIT_SVC_FILE"
        rm -f "$DINIT_SVC_FILE"
    fi

    # 3. runit
    local seen=":" d link
    for d in "$SERVICE_DIR_OVERRIDE" "${SVDIR:-}" "$HOME/.local/service" "$HOME/service" "$HOME/.service" "$XDG_CONFIG_HOME/runit/service"; do
        [[ -n "$d" ]] || continue
        case "$seen" in *":$d:"*) continue ;; esac
        seen+="$d:"
        link="$d/$APP_NAME"
        if [[ -e "$link" || -L "$link" ]]; then
            [[ -d "$d/.s6-svscan" ]] && continue
            info "Removing runit service link: $link"
            if command -v sv >/dev/null 2>&1; then
                sv down "$link" >/dev/null 2>&1 || true
                sv exit "$link" >/dev/null 2>&1 || true
            fi
            if [[ -L "$link" ]]; then
                rm -f "$link"
            elif [[ -d "$link" && "$link" == */"$APP_NAME" ]]; then
                rm -rf "$link"
            fi
        fi
    done
    if [[ -d "$RUNIT_SV_DIR" && "$RUNIT_SV_DIR" == */"$APP_NAME" ]]; then
        info "Removing runit service directory: $RUNIT_SV_DIR"
        rm -rf "$RUNIT_SV_DIR"
    fi

    # 4. s6
    seen=":"
    for d in "$SERVICE_DIR_OVERRIDE" "${S6_SCANDIR:-}" "$XDG_CONFIG_HOME/s6/service" "$HOME/.local/share/s6/service" "$HOME/.s6/service" "$HOME/.s6/scandir"; do
        [[ -n "$d" ]] || continue
        case "$seen" in *":$d:"*) continue ;; esac
        seen+="$d:"
        link="$d/$APP_NAME"
        if [[ -e "$link" || -L "$link" ]]; then
            info "Removing s6 service link: $link"
            if command -v s6-svc >/dev/null 2>&1 && [[ -d "$d/.s6-svscan" ]]; then
                s6-svc -dx "$link" >/dev/null 2>&1 || true
            fi
            if [[ -L "$link" ]]; then
                rm -f "$link"
            elif [[ -d "$link" && "$link" == */"$APP_NAME" ]]; then
                rm -rf "$link"
            fi
            if command -v s6-svscanctl >/dev/null 2>&1 && [[ -d "$d/.s6-svscan" ]]; then
                s6-svscanctl -an "$d" >/dev/null 2>&1 || true
            fi
        fi
    done
    if [[ -d "$S6_SV_DIR" && "$S6_SV_DIR" == */"$APP_NAME" ]]; then
        info "Removing s6 service directory: $S6_SV_DIR"
        rm -rf "$S6_SV_DIR"
    fi
}

setup_udev_and_permissions() {
    info "Configuring udev rule and uinput permissions..."
    if [[ -f "$UDEV_SRC" ]]; then
        run_root cp "$UDEV_SRC" "$UDEV_DEST"
    else
        printf '%s\n' 'KERNEL=="uinput", SUBSYSTEM=="misc", GROUP="input", MODE="0660", TAG+="uaccess", OPTIONS+="static_node=uinput"' \
            | run_root tee "$UDEV_DEST" >/dev/null
    fi
    run_root chmod 644 "$UDEV_DEST"

    printf '%s\n' 'uinput' | run_root tee "$MODULES_LOAD_DEST" >/dev/null
    run_root chmod 644 "$MODULES_LOAD_DEST"
    run_root modprobe uinput >/dev/null 2>&1 || true

    if command -v udevadm >/dev/null 2>&1; then
        run_root udevadm control --reload-rules || true
        run_root udevadm trigger --subsystem-match=misc --sysname-match=uinput || true
    else
        warn "udevadm not found; reload device rules manually or reboot."
    fi

    if getent group input >/dev/null 2>&1; then
        if ! id -nG "$USER" | tr ' ' '\n' | grep -qx 'input'; then
            info "Adding user '$USER' to the 'input' group..."
            run_root usermod -aG input "$USER"
            warn "Log out and back in (or reboot) for the 'input' group change to take effect."
        else
            info "User '$USER' is already in the 'input' group."
        fi
    else
        warn "Group 'input' does not exist on this system; create it or adjust $UDEV_DEST."
    fi
}

check_path() {
    case ":$PATH:" in
        *":$BIN_DIR:"*) ;;
        *)
            warn "$BIN_DIR is not in your PATH."
            warn "Add this to your shell profile (~/.bashrc, ~/.zshrc, etc.):"
            warn "  export PATH=\"\$HOME/.local/bin:\$PATH\""
            ;;
    esac
}

do_install() {
    require_non_root
    if [[ "$SKIP_DEPS" -eq 0 ]]; then
        install_system_deps
    else
        info "Skipping system dependency installation (--skip-deps)."
    fi
    check_python
    install_app_files
    setup_venv
    create_launcher
    create_desktop_entry
    if [[ "$NO_UDEV" -eq 0 ]]; then
        setup_udev_and_permissions
    else
        info "Skipping udev/uinput setup (--no-udev)."
    fi
    if [[ "$INSTALL_SERVICE" -eq 1 ]]; then
        install_user_service
    else
        local detected_init
        detected_init="$(detect_init_system)"
        if [[ "$detected_init" != "unknown" && "$detected_init" != "none" ]]; then
            info "Optional headless user service (detected: $detected_init): ./install.sh --service"
        fi
    fi
    check_path

    info "Installation complete!"
    info "Run from terminal: $APP_NAME"
    info "Headless mode:     $APP_NAME --headless"
    info "Or launch 'Wayland Mouse Turbo' from your application menu."
}

do_remove() {
    require_non_root
    info "Removing $APP_NAME..."

    remove_user_services

    if pgrep -f "python.*-m wayland_mouse_turbo" >/dev/null 2>&1; then
        warn "$APP_NAME appears to be running. Close it to release any grabbed input device."
    fi

    rm -f "$BIN_PATH"
    rm -f "$DESKTOP_PATH"

    if [[ -n "$APP_DIR" && "$APP_DIR" == */"$APP_NAME" && -d "$APP_DIR" ]]; then
        rm -rf "$APP_DIR"
    fi

    if command -v update-desktop-database >/dev/null 2>&1 && [[ -d "$DESKTOP_DIR" ]]; then
        update-desktop-database "$DESKTOP_DIR" >/dev/null 2>&1 || true
    fi

    if [[ "$PURGE" -eq 1 ]]; then
        info "Purging configuration and system udev/module files..."
        if [[ -n "$CONFIG_DIR" && "$CONFIG_DIR" == */"$APP_NAME" && -d "$CONFIG_DIR" ]]; then
            rm -rf "$CONFIG_DIR"
        fi
        if [[ -f "$UDEV_DEST" || -f "$MODULES_LOAD_DEST" ]]; then
            run_root rm -f "$UDEV_DEST" "$MODULES_LOAD_DEST"
            if command -v udevadm >/dev/null 2>&1; then
                run_root udevadm control --reload-rules || true
            fi
        fi
        warn "User '$USER' was left in the 'input' group (it may be used by other tools)."
    else
        info "User config kept at: $CONFIG_DIR"
        info "System udev rule (if installed) kept at: $UDEV_DEST"
        info "Run '$0 remove --purge' to also delete config and udev files."
    fi

    info "Removal complete."
}

parse_args "$@"
case "$ACTION" in
    install) do_install ;;
    remove)  do_remove ;;
esac
