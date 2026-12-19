"""Precision rapidfire state machine.

The engine only generates same-button press/release cycles.  A decision lock
guarantees that no press can be issued after stop() or on_physical_release()
has set the stop flag.
"""

from __future__ import annotations

import enum
import logging
import threading
import time
from typing import Callable, Protocol

log = logging.getLogger(__name__)

NS_PER_SECOND = 1_000_000_000


class VirtualSink(Protocol):
    def press(self, code: int) -> None: ...
    def release(self, code: int) -> None: ...


class State(enum.Enum):
    IDLE = "idle"
    PHYSICAL_BUTTON_HELD = "physical_button_held"
    RAPIDFIRE_ACTIVE = "rapidfire_active"
    STOPPING = "stopping"


class RapidfireEngine:
    def __init__(
        self,
        sink: VirtualSink,
        button_code: int,
        cps: int = 15,
        delay_ms: int = 0,
        press_duty: float = 0.30,
        *,
        clock_ns: Callable[[], int] = time.monotonic_ns,
        on_state_change: Callable[[State], None] | None = None,
    ) -> None:
        self._sink = sink
        self._button = int(button_code)
        self._cps = max(5, min(50, int(cps)))
        self._delay_ns = max(0, int(delay_ms)) * 1_000_000
        self._press_duty = max(0.05, min(0.95, float(press_duty)))
        self._clock_ns = clock_ns
        self._on_state_change = on_state_change

        self._period_ns = NS_PER_SECOND // self._cps
        self._press_ns = max(1_000_000, int(self._period_ns * self._press_duty))

        self._lock = threading.RLock()
        self._decision_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._state = State.IDLE
        self._physical_held = False
        self._virtual_pressed = False

    @property
    def state(self) -> State:
        with self._lock:
            return self._state

    @property
    def button_code(self) -> int:
        return self._button

    @property
    def period_ns(self) -> int:
        return self._period_ns

    def _set_state(self, state: State) -> None:
        with self._lock:
            if self._state == state:
                return
            self._state = state
        if self._on_state_change is not None:
            try:
                self._on_state_change(state)
            except Exception:
                log.exception("State-change callback failed")

    def on_physical_press(self) -> None:
        with self._lock:
            if self._physical_held:
                return
            if self._thread is not None and self._thread.is_alive():
                self._stop.set()
                self._thread.join(timeout=0.5)
            self._physical_held = True
            self._stop.clear()

            if self._delay_ns > 0:
                self._set_state(State.PHYSICAL_BUTTON_HELD)
                target = self._delay_then_run
            else:
                self._set_state(State.RAPIDFIRE_ACTIVE)
                target = self._run_cycle

            self._thread = threading.Thread(
                target=target, name="rapidfire-engine", daemon=True
            )
            self._thread.start()

    def on_physical_release(self) -> None:
        with self._decision_lock:
            self._physical_held = False
            self._stop.set()
            if self._state in (State.PHYSICAL_BUTTON_HELD, State.RAPIDFIRE_ACTIVE):
                self._set_state(State.STOPPING)

    def stop(self) -> None:
        with self._decision_lock:
            self._physical_held = False
            self._stop.set()
            if self._state in (State.PHYSICAL_BUTTON_HELD, State.RAPIDFIRE_ACTIVE):
                self._set_state(State.STOPPING)
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)

    def _sleep_until(self, deadline_ns: int) -> bool:
        while True:
            remaining = deadline_ns - self._clock_ns()
            if remaining <= 0:
                return True
            if self._stop.wait(remaining / NS_PER_SECOND):
                return False

    def _wait_delay(self) -> bool:
        if self._delay_ns <= 0:
            return True
        deadline = self._clock_ns() + self._delay_ns
        return self._sleep_until(deadline)

    def _delay_then_run(self) -> None:
        try:
            if not self._wait_delay():
                return
            self._set_state(State.RAPIDFIRE_ACTIVE)
            self._run_cycle_body()
        finally:
            self._finish()

    def _run_cycle(self) -> None:
        try:
            self._run_cycle_body()
        finally:
            self._finish()

    def _run_cycle_body(self) -> None:
        period = self._period_ns
        press_ns = self._press_ns
        next_press = self._clock_ns()

        try:
            while not self._stop.is_set() and self._physical_held:
                with self._decision_lock:
                    if self._stop.is_set() or not self._physical_held:
                        break
                    self._sink.press(self._button)
                    self._virtual_pressed = True

                if not self._sleep_until(next_press + press_ns):
                    break

                self._sink.release(self._button)
                self._virtual_pressed = False

                if not self._sleep_until(next_press + period):
                    break

                next_press += period
                now = self._clock_ns()
                if next_press < now - period:
                    next_press = now

        finally:
            self._release_if_pressed()

    def _release_if_pressed(self) -> None:
        if not self._virtual_pressed:
            return
        try:
            self._sink.release(self._button)
        except Exception:
            log.exception("Failed to release virtual button")
        finally:
            self._virtual_pressed = False

    def _finish(self) -> None:
        self._set_state(State.STOPPING)
        self._release_if_pressed()
        self._set_state(State.IDLE)
