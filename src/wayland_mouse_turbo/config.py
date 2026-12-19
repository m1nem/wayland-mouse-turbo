"""JSON-backed configuration manager."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

import evdev.ecodes as e

from .constants import APP_NAME, TRIGGER_BUTTONS

log = logging.getLogger(__name__)

DEFAULT_CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
CONFIG_PATH = DEFAULT_CONFIG_DIR / APP_NAME / "config.json"


@dataclass
class Config:
    device_path: str = ""
    device_name: str = ""
    device_phys: str = ""
    device_uniq: str = ""

    button_code: int = e.BTN_SIDE
    enabled: bool = False
    cps: int = 15
    delay_ms: int = 0
    pass_through_when_disabled: bool = True
    press_duty: float = 0.30

    def clamp(self) -> None:
        self.cps = max(5, min(50, int(self.cps)))
        self.delay_ms = max(0, min(5000, int(self.delay_ms)))
        self.press_duty = max(0.05, min(0.95, float(self.press_duty)))
        valid = {code for _, code in TRIGGER_BUTTONS}
        if self.button_code not in valid:
            self.button_code = e.BTN_SIDE

    @classmethod
    def load(cls, path: Path | None = None) -> "Config":
        path = path or CONFIG_PATH
        if not path.exists():
            return cls()
        try:
            data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
            known = {f.name for f in fields(cls)}
            cfg = cls(**{k: v for k, v in data.items() if k in known})
            cfg.clamp()
            return cfg
        except (OSError, ValueError, TypeError) as exc:
            log.warning("Could not load config from %s: %s", path, exc)
            return cls()

    def save(self, path: Path | None = None) -> None:
        path = path or CONFIG_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)

    def copy(self) -> "Config":
        return Config(**asdict(self))
