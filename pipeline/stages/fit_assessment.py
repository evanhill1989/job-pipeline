"""Stage 1: Fit Assessment — honest evaluation of candidate-to-JD fit."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from pipeline import llm, prompts
from pipeline.models import FitAssessment, FitItem, RunState
from pipeline.profile import Profile, render_for_prompt
from pipeline.state import update_stage

MODEL = "claude-opus-4-7"
TEMPERATURE = 0.2
MAX_TOKENS = 4096

# Profile sections rendered for Stage 1 (§5.4)
PROFILE_SECTIONS = ["identity", "experience", "technical_skills", "domain_skills"]


def run(
    state: RunState,
    run_dir: Path,
    profile: Profile,
    logger: logging.Logger,
) -> FitAssessment:
    """
    Load JD, render profile, call Opus for structured fit assessment,
    write JSON + Markdown artifacts, update state.yaml.
    """
    logger.info("Stage 1: Fit Assessment starting (model=%s)", MODEL)

    jd_path = run_dir / state.jd_path
    jd_text = jd_path.read_text(encoding="utf-8").strip()
    logger.info("Loaded JD: %d chars from %s", len(jd_text), jd_path)

    profile_block = render_for_prompt(profile, PROFILE_SECTIONS)
    logger.info("Profile block rendered: %d chars", len(profile_block))

    system_prompt = prompts.render(
        "fit_assessment",
        jd=jd_text,
        profile_block=profile_block,
    )

    user_msg = (
        "Analyze the candidate profile against the job description above. "
        "Call the record_fit_assessment tool with your complete, honest assessment. "
        "Be specific — cite actual JD language and profile evidence."
    )

    assessment: FitAssessment = llm.structured_call(
        MODEL,
        system_prompt,
        user_msg,
        FitAssessment,
        temperature=TEMPERATURE,
        max_tokens=MAX_TOKENS,
        logger=logger,
    )

    _write_json(assessment, run_dir)
    _write_markdown(assessment, state.company, state.role, run_dir)

    update_stage(
        run_dir,
        "fit_assessment",
        status="complete",
        model=MODEL,
    )
    logger.info("Stage 1 complete. Output: 01_fit_assessment.{json,md}")

    return assessment


def _write_json(assessment: FitAssessment, run_dir: Path) -> None:
    out = run_dir / "01_fit_assessment.json"
    out.write_text(
        json.dumps(assessment.model_dump(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def _write_markdown(
    assessment: FitAssessment, company: str, role: str, run_dir: Path
) -> None:
    out = run_dir / "01_fit_assessment.md"
    out.write_text(_render_markdown(assessment, company, role), encoding="utf-8")


def _render_markdown(assessment: FitAssessment, company: str, role: str) -> str:
    lines: list[str] = []

    lines += [
        f"# Fit Assessment: {company} - {role}",
        "",
        f"**Recommendation:** {assessment.overall_recommendation} (confidence: {assessment.confidence})",
        "",
        "## Role summary",
        "",
        assessment.role_summary.strip(),
        "",
        "## Candidate fit summary",
        "",
        assessment.candidate_fit_summary.strip(),
        "",
        "## Strengths",
        "",
    ]
    for item in assessment.strengths:
        lines.append(f"- **{item.point}** - {item.evidence}")
    lines.append("")

    lines += ["## Gaps", ""]
    for item in assessment.gaps:
        lines.append(f"- **[{item.severity}] {item.point}** - {item.evidence}")
    lines.append("")

    if assessment.flags:
        lines += ["## Flags", ""]
        for item in assessment.flags:
            lines.append(f"- **[{item.severity}] {item.point}** - {item.evidence}")
        lines.append("")

    lines += [
        "## Keyword targets",
        "",
        ", ".join(assessment.keyword_targets),
        "",
        "## Central themes",
        "",
    ]
    for i, theme in enumerate(assessment.central_themes, 1):
        lines.append(f"{i}. {theme}")
    lines += [
        "",
        "---",
        "",
        "_Edit this file freely before resuming. "
        "Downstream stages read this markdown as the source of truth._",
    ]

    return "\n".join(lines)
