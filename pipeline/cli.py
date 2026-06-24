"""CLI entry point. Commands: validate-profile, run, resume, list, show."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.tree import Tree

from pipeline import config
from pipeline.profile import estimate_tokens, load as load_profile, render_for_prompt
from pipeline.state import (
    acknowledge_checkpoint,
    create_run,
    read_state,
    resolve_run_slug,
    setup_run_logger,
    update_stage,
)

app = typer.Typer(
    name="pipeline",
    help="SE / PSE job application pipeline.",
    no_args_is_help=True,
)
console = Console(highlight=False, force_terminal=True)

OK = "[OK]"
FAIL = "[FAIL]"
WARN = "[WARN]"


# ---------------------------------------------------------------------------
# validate-profile
# ---------------------------------------------------------------------------

@app.command("validate-profile")
def validate_profile(
    profile_path: Optional[Path] = typer.Option(
        None, "--profile", "-p", help="Path to profile.yaml (default: profile.yaml)"
    ),
) -> None:
    """Validate profile.yaml against the schema."""
    path = profile_path or config.PROFILE_PATH
    try:
        profile = load_profile(path)
    except FileNotFoundError as exc:
        console.print(f"[red]{FAIL}[/red] {exc}")
        raise typer.Exit(1)
    except Exception as exc:
        console.print(f"[red]{FAIL}[/red] Validation failed: {exc}")
        raise typer.Exit(1)

    console.print(f"[green]{OK}[/green] Profile valid: [bold]{path}[/bold]")
    console.print(f"  Identity         : {profile.identity.name} - {profile.identity.current_title}")
    console.print(f"  Experience       : {len(profile.experience)} roles")
    console.print(f"  Technical skills : {len(profile.technical_skills)}")
    console.print(f"  Domain skills    : {len(profile.domain_skills)}")
    console.print(f"  Stories          : {len(profile.stories)}")

    all_sections = [
        "identity", "experience", "technical_skills",
        "domain_skills", "stories", "career_narrative",
        "certifications", "education",
    ]
    full_render = render_for_prompt(profile, all_sections)
    tokens = estimate_tokens(full_render)
    if tokens > 6_000:
        console.print(
            f"  [yellow]{WARN} Full-profile token estimate: ~{tokens:,} (>6k - may bloat prompts)[/yellow]"
        )
    else:
        console.print(f"  Token estimate (full) : ~{tokens:,}")


# ---------------------------------------------------------------------------
# run
# ---------------------------------------------------------------------------

@app.command("run")
def run_pipeline(
    jd_path: Path = typer.Argument(..., help="Path to job description text file"),
    urls: Optional[Path] = typer.Option(None, "--urls", help="Text file with one URL per line"),
    company: Optional[str] = typer.Option(None, "--company", help="Company name"),
    role: Optional[str] = typer.Option(None, "--role", help="Role / job title"),
    slug: Optional[str] = typer.Option(None, "--slug", help="Override auto-generated run slug"),
    profile_path: Optional[Path] = typer.Option(
        None, "--profile", "-p", help="Path to profile.yaml"
    ),
) -> None:
    """Start a new pipeline run for a job description."""
    if not jd_path.exists():
        console.print(f"[red]{FAIL}[/red] JD file not found: {jd_path}")
        raise typer.Exit(1)
    if urls is not None and not urls.exists():
        console.print(f"[red]{FAIL}[/red] URLs file not found: {urls}")
        raise typer.Exit(1)

    # Load and validate profile up front — fail fast before any API calls
    profile_file = profile_path or config.PROFILE_PATH
    try:
        profile = load_profile(profile_file)
    except Exception as exc:
        console.print(f"[red]{FAIL}[/red] Profile error: {exc}")
        raise typer.Exit(1)

    run_company = company or "unknown"
    run_role = role or "role"
    if not company or not role:
        console.print(
            f"[yellow]{WARN}[/yellow]  --company / --role not supplied; using placeholder slug.\n"
            "  (Auto-extraction from JD via LLM is not yet implemented - use the flags for now.)"
        )

    runs_dir = config.RUNS_DIR
    final_slug = resolve_run_slug(runs_dir, run_company, run_role, slug)
    run_dir, state = create_run(runs_dir, final_slug, run_company, run_role, jd_path, urls)

    console.print(f"[green]{OK}[/green] Run created: [bold]{final_slug}[/bold]")
    if urls:
        console.print(f"  URLs: {run_dir / 'inputs' / 'urls.txt'}")

    logger = setup_run_logger(run_dir)
    logger.info("Run created: slug=%s company=%s role=%s", final_slug, run_company, run_role)

    # --- Stage 1: Fit Assessment ---
    console.print("\n[dim]Running Stage 1: Fit Assessment (claude-opus-4-7)...[/dim]")
    update_stage(run_dir, "fit_assessment", status="running")

    from pipeline.stages import fit_assessment

    try:
        assessment = fit_assessment.run(state, run_dir, profile, logger)
    except Exception as exc:
        update_stage(run_dir, "fit_assessment", status="failed", error=str(exc))
        logger.exception("Stage 1 failed")
        console.print(f"\n[red]{FAIL}[/red] Stage 1 failed: {exc}")
        console.print(f"\n  Check {run_dir / 'run.log'} for details.")
        raise typer.Exit(1)

    # --- Checkpoint: halt and instruct user ---
    md_path = run_dir / "01_fit_assessment.md"
    console.print(f"\n[green]{OK}[/green] Fit assessment complete.")
    console.print(f"\n  File: {md_path}")
    console.print(
        "\nReview and edit this file. Your edits become the source of truth for"
        "\nstages 2-5. When ready:\n"
    )
    console.print(f"  pipeline resume {state.run_slug}\n")


# ---------------------------------------------------------------------------
# resume
# ---------------------------------------------------------------------------

@app.command("resume")
def resume_run(
    run_slug: str = typer.Argument(..., help="Run slug to resume"),
    profile_path: Optional[Path] = typer.Option(
        None, "--profile", "-p", help="Path to profile.yaml"
    ),
) -> None:
    """Resume a run from Stage 2 after reviewing the fit assessment."""
    run_dir = config.RUNS_DIR / run_slug
    if not run_dir.exists():
        console.print(f"[red]{FAIL}[/red] Run not found: {run_slug}")
        raise typer.Exit(1)

    state = read_state(run_dir)

    fa = state.stages.get("fit_assessment")
    if not fa or fa.status != "complete":
        console.print(
            f"[red]{FAIL}[/red] Stage 1 not complete "
            f"(status: {fa.status if fa else 'missing'}). Run `pipeline run` first."
        )
        raise typer.Exit(1)

    if not (run_dir / "01_fit_assessment.md").exists():
        console.print(f"[red]{FAIL}[/red] 01_fit_assessment.md not found in {run_dir}")
        raise typer.Exit(1)

    profile_file = profile_path or config.PROFILE_PATH
    try:
        profile = load_profile(profile_file)
    except Exception as exc:
        console.print(f"[red]{FAIL}[/red] Profile error: {exc}")
        raise typer.Exit(1)

    logger = setup_run_logger(run_dir)
    acknowledge_checkpoint(run_dir)
    logger.info("Checkpoint acknowledged. Starting stages 2-5.")

    console.print(f"[bold]{state.run_slug}[/bold]  {state.company} - {state.role}")
    console.print("[dim]Checkpoint acknowledged. Running stages 2-5...[/dim]\n")

    # --- Fetcher (pre-Stage 2) ---
    from pipeline.fetcher import fetch_all
    console.print("[dim]Fetching URLs...[/dim]")
    written = fetch_all(run_dir, logger)
    if written:
        console.print(f"  Fetched {len(written)} source(s)")
    else:
        console.print("  No URLs to fetch")

    # --- Stages 2-5 ---
    from pipeline.stages import research_brief, resume_spec, cover_letter, interview_prep

    stage_plan = [
        ("research_brief",  "Stage 2: Research Brief",   research_brief.run),
        ("resume_spec",     "Stage 3: Resume Spec",      resume_spec.run),
        ("cover_letter",    "Stage 4: Cover Letter",     cover_letter.run),
        ("interview_prep",  "Stage 5: Interview Prep",   interview_prep.run),
    ]

    for stage_key, label, stage_fn in stage_plan:
        console.print(f"[dim]Running {label}...[/dim]")
        update_stage(run_dir, stage_key, status="running")
        try:
            stage_fn(state, run_dir, profile, logger)
        except Exception as exc:
            update_stage(run_dir, stage_key, status="failed", error=str(exc))
            logger.exception("%s failed", label)
            console.print(f"\n[red]{FAIL}[/red] {label} failed: {exc}")
            console.print(f"  Check {run_dir / 'run.log'} for details.")
            raise typer.Exit(1)
        console.print(f"  [green]{OK}[/green] {label} complete")

    # --- Done ---
    console.print(f"\n[green]{OK}[/green] Pipeline complete. All outputs in:\n  {run_dir}\n")


# ---------------------------------------------------------------------------
# rerun
# ---------------------------------------------------------------------------

# Stages eligible for rerun and the output files they require to already exist.
_RERUNNABLE: dict[str, tuple[str, list[str]]] = {
    "research_brief": ("Stage 2: Research Brief",  ["01_fit_assessment.md"]),
    "resume_spec":    ("Stage 3: Resume Spec",      ["01_fit_assessment.md"]),
    "cover_letter":   ("Stage 4: Cover Letter",     ["01_fit_assessment.md", "02_research_brief.md"]),
    "interview_prep": ("Stage 5: Interview Prep",   ["01_fit_assessment.md", "02_research_brief.md"]),
}


@app.command("rerun")
def rerun_stage(
    run_slug: str = typer.Argument(..., help="Run slug"),
    stage: str = typer.Option(..., "--stage", "-s", help=(
        "Stage to re-run: research_brief, resume_spec, cover_letter, interview_prep"
    )),
    profile_path: Optional[Path] = typer.Option(
        None, "--profile", "-p", help="Path to profile.yaml"
    ),
) -> None:
    """Re-run a single stage in place, overwriting only its outputs."""
    if stage not in _RERUNNABLE:
        valid = ", ".join(_RERUNNABLE)
        console.print(f"[red]{FAIL}[/red] Unknown stage '{stage}'. Valid: {valid}")
        raise typer.Exit(1)

    run_dir = config.RUNS_DIR / run_slug
    if not run_dir.exists():
        console.print(f"[red]{FAIL}[/red] Run not found: {run_slug}")
        raise typer.Exit(1)

    label, required_files = _RERUNNABLE[stage]

    # Check prerequisite output files exist on disk
    for fname in required_files:
        if not (run_dir / fname).exists():
            console.print(f"[red]{FAIL}[/red] Required file missing: {fname}")
            console.print(f"  Run `pipeline resume {run_slug}` to produce it first.")
            raise typer.Exit(1)

    state = read_state(run_dir)

    profile_file = profile_path or config.PROFILE_PATH
    try:
        profile = load_profile(profile_file)
    except Exception as exc:
        console.print(f"[red]{FAIL}[/red] Profile error: {exc}")
        raise typer.Exit(1)

    from pipeline.stages import cover_letter, interview_prep, research_brief, resume_spec

    stage_fn = {
        "research_brief": research_brief.run,
        "resume_spec":    resume_spec.run,
        "cover_letter":   cover_letter.run,
        "interview_prep": interview_prep.run,
    }[stage]

    logger = setup_run_logger(run_dir)
    logger.info("rerun: stage=%s", stage)
    console.print(f"[dim]Re-running {label}...[/dim]")

    update_stage(run_dir, stage, status="running")
    try:
        stage_fn(state, run_dir, profile, logger)
    except Exception as exc:
        update_stage(run_dir, stage, status="failed", error=str(exc))
        logger.exception("rerun %s failed", stage)
        console.print(f"[red]{FAIL}[/red] {label} failed: {exc}")
        console.print(f"  Check {run_dir / 'run.log'} for details.")
        raise typer.Exit(1)

    console.print(f"[green]{OK}[/green] {label} complete")


# ---------------------------------------------------------------------------
# list
# ---------------------------------------------------------------------------

@app.command("list")
def list_runs() -> None:
    """List all runs with status."""
    runs_dir = config.RUNS_DIR
    if not runs_dir.exists() or not any(runs_dir.iterdir()):
        console.print("[dim]No runs found.[/dim]")
        return
    for run_dir in sorted(runs_dir.iterdir()):
        if not run_dir.is_dir():
            continue
        try:
            state = read_state(run_dir)
            fa = state.stages.get("fit_assessment")
            status_str = fa.status if fa else "?"
            color = {"complete": "green", "failed": "red", "running": "yellow"}.get(
                status_str, "dim"
            )
            console.print(
                f"  [{color}]{state.run_slug}[/{color}]"
                f"  {state.company} - {state.role}"
                f"  [dim]({state.created_at.date()})[/dim]"
            )
        except Exception:
            console.print(f"  {run_dir.name}  [dim](unreadable state)[/dim]")


# ---------------------------------------------------------------------------
# show
# ---------------------------------------------------------------------------

@app.command("show")
def show_run(
    run_slug: str = typer.Argument(..., help="Run slug to inspect"),
) -> None:
    """Display state.yaml and file tree for a run."""
    run_dir = config.RUNS_DIR / run_slug
    if not run_dir.exists():
        console.print(f"[red]{FAIL}[/red] Run not found: {run_slug}")
        raise typer.Exit(1)

    state = read_state(run_dir)
    console.print(f"[bold]{state.run_slug}[/bold]  {state.company} - {state.role}")
    console.print(f"  Created   : {state.created_at}")
    console.print(f"  Checkpoint: {'acknowledged' if state.checkpoint_acknowledged else 'pending'}")
    console.print()
    console.print("Stages:")
    for name, s in state.stages.items():
        color = {"complete": "green", "failed": "red", "running": "yellow", "pending": "dim"}.get(
            s.status, "dim"
        )
        suffix = ""
        if s.completed_at:
            suffix = f"  completed {s.completed_at.isoformat()}"
        if s.model:
            suffix += f"  [{s.model}]"
        if s.input_tokens and s.output_tokens:
            suffix += f"  in:{s.input_tokens} out:{s.output_tokens}"
        console.print(f"  [{color}]{name}: {s.status}[/{color}]{suffix}")

    console.print()
    tree = Tree(f"[bold]{run_dir.name}/[/bold]")
    for child in sorted(run_dir.rglob("*")):
        rel = child.relative_to(run_dir)
        parts = rel.parts
        node = tree
        for part in parts[:-1]:
            found = None
            for branch in node.children:
                if branch.label == f"[bold]{part}/[/bold]":
                    found = branch
                    break
            node = found if found else node.add(f"[bold]{part}/[/bold]")
        if child.is_file():
            node.add(parts[-1])
    console.print(tree)


if __name__ == "__main__":
    app()
