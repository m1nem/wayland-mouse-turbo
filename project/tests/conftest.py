"""Shared pytest fixtures."""

from __future__ import annotations

import threading
import time

import pytest


class RecordingSink:
    """Records press/release calls with monotonic timestamps."""

    def __init__(self) -> None:
        self.events: list[tuple[int, str, int]] = []
        self._lock = threading.Lock()

    def press(self, code: int) -> None:
        with self._lock:
            self.events.append((time.monotonic_ns(), "press", code))

    def release(self, code: int) -> None:
        with self._lock:
            self.events.append((time.monotonic_ns(), "release", code))

    def presses(self) -> list[tuple[int, str, int]]:
        return [e for e in self.events if e[1] == "press"]

    def releases(self) -> list[tuple[int, str, int]]:
        return [e for e in self.events if e[1] == "release"]


@pytest.fixture
def sink() -> RecordingSink:
    return RecordingSink()
