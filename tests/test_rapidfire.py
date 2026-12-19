"""Rapidfire engine tests: same-button, timing, immediate stop, no stuck button."""

from __future__ import annotations

import time

import evdev.ecodes as e

from tests.conftest import RecordingSink
from wayland_mouse_turbo.rapidfire import RapidfireEngine, State


def test_rapidfire_uses_same_button(sink: RecordingSink) -> None:
    engine = RapidfireEngine(sink, e.BTN_SIDE, cps=25, delay_ms=0)
    engine.on_physical_press()
    time.sleep(0.12)
    engine.on_physical_release()
    engine.stop()

    assert sink.events, "no events generated"
    assert all(code == e.BTN_SIDE for _, _, code in sink.events)


def test_alternating_press_release(sink: RecordingSink) -> None:
    engine = RapidfireEngine(sink, e.BTN_EXTRA, cps=20, delay_ms=0)
    engine.on_physical_press()
    time.sleep(0.18)
    engine.on_physical_release()
    engine.stop()

    presses = sink.presses()
    releases = sink.releases()
    assert len(presses) >= 2
    assert len(releases) >= 2
    for i, (_, kind, _) in enumerate(sink.events):
        expected = "press" if i % 2 == 0 else "release"
        assert kind == expected, f"event {i} was {kind}, expected {expected}"


def test_timing_is_approximately_correct(sink: RecordingSink) -> None:
    cps = 20
    period_ns = 1_000_000_000 // cps
    engine = RapidfireEngine(sink, e.BTN_SIDE, cps=cps, delay_ms=0)
    engine.on_physical_press()
    time.sleep(0.32)
    engine.on_physical_release()
    engine.stop()

    presses = sink.presses()
    assert len(presses) >= 4
    intervals = [presses[i + 1][0] - presses[i][0] for i in range(len(presses) - 1)]
    for interval in intervals:
        assert abs(interval - period_ns) < period_ns * 0.6, interval


def test_no_press_after_release(sink: RecordingSink) -> None:
    engine = RapidfireEngine(sink, e.BTN_SIDE, cps=50, delay_ms=0)
    engine.on_physical_press()
    time.sleep(0.08)
    engine.on_physical_release()
    release_time = time.monotonic_ns()
    time.sleep(0.10)
    engine.stop()

    late_presses = [ev for ev in sink.presses() if ev[0] > release_time]
    assert not late_presses, f"press after release: {late_presses}"
    assert sink.events[-1][1] == "release", "last event must be a release"


def test_stop_releases_pressed_button(sink: RecordingSink) -> None:
    engine = RapidfireEngine(sink, e.BTN_SIDE, cps=50, delay_ms=0)
    engine.on_physical_press()
    time.sleep(0.03)
    engine.stop()
    engine.stop()

    if sink.presses():
        assert sink.events[-1][1] == "release", "button left pressed after stop"
    assert engine.state == State.IDLE


def test_delay_prevents_early_press(sink: RecordingSink) -> None:
    engine = RapidfireEngine(sink, e.BTN_SIDE, cps=20, delay_ms=150)
    engine.on_physical_press()
    time.sleep(0.05)
    assert not sink.presses(), "pressed before configured delay"
    engine.on_physical_release()
    engine.stop()
    assert engine.state == State.IDLE


def test_release_during_delay_produces_no_click(sink: RecordingSink) -> None:
    engine = RapidfireEngine(sink, e.BTN_SIDE, cps=20, delay_ms=200)
    engine.on_physical_press()
    time.sleep(0.02)
    engine.on_physical_release()
    engine.stop()
    assert sink.events == [], "release during delay must not click"


def test_physical_release_stops_immediately(sink: RecordingSink) -> None:
    engine = RapidfireEngine(sink, e.BTN_SIDE, cps=10, delay_ms=0)
    engine.on_physical_press()
    time.sleep(0.12)
    start = time.monotonic()
    engine.on_physical_release()
    engine.stop()
    elapsed = time.monotonic() - start
    assert elapsed < 0.20, "stop took too long"
