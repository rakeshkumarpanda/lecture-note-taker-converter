"""Progress reporting.

The desktop app runs the engine as a child process and reads one JSON object
per line from stdout. People running the CLI by hand get readable lines.
"""
from __future__ import annotations

import json
import sys
import time


class Progress:
    def __init__(self, json_mode: bool = False, stream=None):
        self.json_mode = json_mode
        self.stream = stream or sys.stdout
        self.started = time.time()

    def _emit(self, kind: str, message: str, **extra) -> None:
        if self.json_mode:
            payload = {"type": kind, "message": message, "elapsed": round(time.time() - self.started, 1)}
            payload.update(extra)
            self.stream.write(json.dumps(payload) + "\n")
        else:
            pct = extra.get("percent")
            prefix = f"[{pct:3.0f}%] " if isinstance(pct, (int, float)) else ""
            self.stream.write(f"{prefix}{message}\n")
        self.stream.flush()

    def step(self, message: str, percent: float | None = None) -> None:
        self._emit("step", message, percent=percent)

    def info(self, message: str) -> None:
        self._emit("info", message)

    def warn(self, message: str) -> None:
        self._emit("warning", message)

    def need(self, message: str, **extra) -> None:
        """Asks the desktop app for help it can give, such as playing a video link
        in the background when it cannot be downloaded."""
        self._emit("need", message, **extra)

    def done(self, message: str, **extra) -> None:
        self._emit("done", message, percent=100, **extra)

    def error(self, message: str) -> None:
        self._emit("error", message)


class Silent(Progress):
    def _emit(self, kind, message, **extra):  # noqa: D401
        pass
