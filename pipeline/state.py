"""Run directory creation, state.yaml read/write, slug management, and logging setup."""

from __future__ import annotations

import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path

import yaml

from pipeline.models import RunState, StageState
from pipeline.slugify import make_run_slug, unique_slug


def _utcnow() -> datetime:
    return datetime.now(tz=timezone.utc).replace(microsecond=0)


def create_run(
    runs_dir: Path,
    slug: str,
    company: str,
    role: str,
    jd_path: Path,
    urls_path: Path | None = None,
) -> tuple[Path, RunState]:
    """Create run directory, copy inputs, write initial state.yaml. Returns (run_dir, state)."""
    run_dir = runs_dir / slug
    run_dir.mkdir(parents=True, exist_ok=True)
    inputs_dir = run_dir / "inputs"
    inputs_dir.mkdir(exist_ok=True)
    (inputs_dir / "fetched").mkdir(exist_ok=True)

    shutil.copy2(jd_path, inputs_dir / "jd.txt")

    urls_rel: str | None = None
    if urls_path is not None:
        shutil.copy2(urls_path, inputs_dir / "urls.txt")
        urls_rel = "inputs/urls.txt"

    state = RunState(
        run_slug=slug,
        created_at=_utcnow(),
        company=company,
        role=role,
        jd_path="inputs/jd.txt",
        urls_path=urls_rel,
    )
    write_state(run_dir, state)
    return run_dir, state


def write_state(run_dir: Path, state: RunState) -> None:
    data = state.model_dump(mode="json")
    with open(run_dir / "state.yaml", "w", encoding="utf-8") as f:
        yaml.dump(data, f, default_flow_style=False, allow_unicode=True, sort_keys=False)


def read_state(run_dir: Path) -> RunState:
    state_path = run_dir / "state.yaml"
    if not state_path.exists():
        raise FileNotFoundError(f"state.yaml not found in {run_dir}")
    with open(state_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return RunState.model_validate(data)


def update_stage(
    run_dir: Path,
    stage_name: str,
    *,
    status: str,
    model: str | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    error: str | None = None,
) -> RunState:
    """Update a single stage's state and persist. Returns updated RunState."""
    state = read_state(run_dir)
    stage = state.stages.get(stage_name, StageState())
    stage.status = status  # type: ignore[assignment]
    if status == "complete":
        stage.completed_at = _utcnow()
    if model is not None:
        stage.model = model
    if input_tokens is not None:
        stage.input_tokens = input_tokens
    if output_tokens is not None:
        stage.output_tokens = output_tokens
    if error is not None:
        stage.error = error
    state.stages[stage_name] = stage
    write_state(run_dir, state)
    return state


def resolve_run_slug(
    runs_dir: Path,
    company: str,
    role: str,
    slug_override: str | None = None,
) -> str:
    """Generate and deduplicate a run slug."""
    base = slug_override or make_run_slug(company, role)
    return unique_slug(runs_dir, base)


def acknowledge_checkpoint(run_dir: Path) -> RunState:
    """Set checkpoint_acknowledged=True and persist."""
    state = read_state(run_dir)
    state.checkpoint_acknowledged = True
    write_state(run_dir, state)
    return state


def setup_run_logger(run_dir: Path) -> logging.Logger:
    """Create a logger that writes INFO+ to run.log. Safe to call multiple times."""
    name = f"pipeline.{run_dir.name}"
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)
    if not logger.handlers:
        fh = logging.FileHandler(run_dir / "run.log", encoding="utf-8")
        fh.setLevel(logging.INFO)
        fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s: %(message)s"))
        logger.addHandler(fh)
    return logger
