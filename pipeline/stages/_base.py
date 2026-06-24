"""Stage protocol and shared helpers. Each stage module exports run(state) -> output."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from pipeline.models import RunState


class Stage(Protocol):
    def run(self, state: RunState, run_dir: Path) -> object:
        ...
