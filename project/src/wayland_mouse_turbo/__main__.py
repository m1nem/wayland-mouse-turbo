"""Entry point: GUI by default, optional headless mode."""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import time

from .config import Config
from .worker import InputWorker

log = logging.getLogger(__name__)


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def _run_headless(config: Config) -> int:
    worker = InputWorker(
        config,
        status_cb=lambda state, detail: log.info("status=%s detail=%s", state, detail),
    )
    worker.start()

    stop_requested = False

    def _signal_handler(_signum: int, _frame: object) -> None:
        nonlocal stop_requested
        stop_requested = True
        worker.stop()

    signal.signal(signal.SIGINT, _signal_handler)
    signal.signal(signal.SIGTERM, _signal_handler)

    try:
        while worker.is_alive() and not stop_requested:
            time.sleep(0.25)
    finally:
        worker.stop()
        worker.join(timeout=3.0)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="wayland-mouse-turbo",
        description="Same-button mouse rapidfire for Wayland using evdev/uinput.",
    )
    parser.add_argument("--headless", action="store_true", help="Run without GUI")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging")
    args = parser.parse_args(argv)

    _setup_logging(args.verbose)
    config = Config.load()

    if args.headless:
        return _run_headless(config)

    from .gui import TurboApplication

    app = TurboApplication(config)
    return app.run([sys.argv[0]])


if __name__ == "__main__":
    raise SystemExit(main())
