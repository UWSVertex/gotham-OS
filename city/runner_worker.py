"""Runs approved mission steps inside the Gotham process.

Before this, the crew only worked while `gotham-runner` ran in another terminal. This worker
does the same job in a thread of the Gotham process: it claims the next queued step with the
same atomic claim the standalone runner uses, runs the agent with `run_step`, and records the
result. Both can run together; a step is claimed once, so it never runs twice.

It is on only when the Copilot CLI is installed on this machine. Set GOTHAM_INLINE_RUNNER=0
to turn it off.
"""
from __future__ import annotations

import logging
import os
import shutil
import socket
import threading
from pathlib import Path

from django.db import close_old_connections

from . import missions
from .vault import current_workspace_root

logger = logging.getLogger(__name__)

PROVIDERS = ["Copilot"]
POLL_SECONDS = 3
OFF_VALUES = {"0", "false", "off", "no"}


def inline_runner_enabled() -> bool:
    if os.environ.get("GOTHAM_INLINE_RUNNER", "1").strip().lower() in OFF_VALUES:
        return False
    return shutil.which("copilot") is not None


class InlineRunner:
    """A background thread that takes mission steps one at a time."""

    def __init__(self, vault: Path, poll: float = POLL_SECONDS, name: str | None = None):
        self.vault = Path(vault)
        self.poll = poll
        self.runner_name = name or f"{socket.gethostname()} (built in)"
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def run_once(self) -> bool:
        """Take and run at most one step. Returns True if a step was run."""
        # Imported here: the runner script lives in integrations/ and only needs the standard library.
        from integrations.gotham_runner import run_step

        step = missions.claim_step(PROVIDERS, self.runner_name)
        if step is None:
            return False
        payload = missions.step_payload(step)
        logger.info("Inline runner: step %s (%s)", step.id, payload["agent_name"])
        ok, output, error = run_step(payload, str(self.vault), dict(os.environ))
        missions.finish_step(step, ok, output, error, self.vault)
        return True

    def _loop(self) -> None:
        while not self._stop.is_set():
            busy = False
            try:
                busy = self.run_once()
            except Exception:
                logger.exception("Inline runner stopped a step with an unexpected error")
            finally:
                close_old_connections()
            if not busy:
                self._stop.wait(self.poll)

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="gotham-inline-runner", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)


def start_inline_runner(vault: Path | None = None) -> InlineRunner | None:
    """Start the worker if it is enabled here; returns None when it is off."""
    if not inline_runner_enabled():
        return None
    if vault is None:
        vault = os.environ.get("GOTHAM_VAULT") or current_workspace_root()
    runner = InlineRunner(Path(vault))
    runner.start()
    logger.info("Inline runner started: mission steps run in Gotham (vault %s)", vault)
    return runner
