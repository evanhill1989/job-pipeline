"""Tests for run state management."""

import pytest
from pathlib import Path
from pipeline.state import create_run, read_state, write_state, update_stage
from pipeline.slugify import make_run_slug, unique_slug


def test_make_run_slug():
    slug = make_run_slug("Acme Corp", "Pre-Sales Engineer", "2026-05-05")
    assert slug == "acme-corp-pre-sales-engineer-2026-05-05"


def test_unique_slug_no_collision(tmp_path):
    slug = unique_slug(tmp_path, "acme-se-2026-05-05")
    assert slug == "acme-se-2026-05-05"


def test_unique_slug_collision(tmp_path):
    (tmp_path / "acme-se-2026-05-05").mkdir()
    slug = unique_slug(tmp_path, "acme-se-2026-05-05")
    assert slug == "acme-se-2026-05-05-2"


def test_create_run(tmp_path):
    jd = tmp_path / "jd.txt"
    jd.write_text("Job description content.")
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()

    run_dir, state = create_run(runs_dir, "acme-se-2026-05-05", "Acme", "SE", jd)

    assert run_dir.exists()
    assert (run_dir / "inputs" / "jd.txt").read_text() == "Job description content."
    assert (run_dir / "state.yaml").exists()
    assert state.run_slug == "acme-se-2026-05-05"
    assert state.company == "Acme"


def test_round_trip_state(tmp_path):
    jd = tmp_path / "jd.txt"
    jd.write_text("JD text.")
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()

    run_dir, original = create_run(runs_dir, "test-slug", "TestCo", "SE", jd)
    loaded = read_state(run_dir)
    assert loaded.run_slug == original.run_slug
    assert loaded.company == original.company
    assert loaded.stages["fit_assessment"].status == "pending"


def test_update_stage(tmp_path):
    jd = tmp_path / "jd.txt"
    jd.write_text("JD text.")
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()

    run_dir, _ = create_run(runs_dir, "test-slug", "TestCo", "SE", jd)
    updated = update_stage(
        run_dir, "fit_assessment",
        status="complete",
        model="claude-opus-4-7",
        input_tokens=1000,
        output_tokens=500,
    )
    assert updated.stages["fit_assessment"].status == "complete"
    assert updated.stages["fit_assessment"].model == "claude-opus-4-7"
