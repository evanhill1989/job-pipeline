"""Stage 2: Company & Role Research Brief."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from pipeline import llm, prompts
from pipeline.fetcher import load_fetched_sources
from pipeline.models import ResearchBrief, RunState
from pipeline.profile import Profile, render_for_prompt
from pipeline.state import update_stage

MODEL = "claude-sonnet-4-6"
TEMPERATURE = 0.2
MAX_TOKENS = 4096

PROFILE_SECTIONS = ["identity_positioning"]


def run(
    state: RunState,
    run_dir: Path,
    profile: Profile,
    logger: logging.Logger,
) -> ResearchBrief:
    """Load JD + fetched sources + fit assessment, produce a grounded research brief."""
    logger.info("Stage 2: Research Brief starting (model=%s)", MODEL)

    jd_text = (run_dir / state.jd_path).read_text(encoding="utf-8").strip()
    fit_assessment_md = (run_dir / "01_fit_assessment.md").read_text(encoding="utf-8")
    fetched_sources = load_fetched_sources(run_dir)
    profile_block = render_for_prompt(profile, PROFILE_SECTIONS)

    logger.info(
        "Stage 2 inputs: jd=%d chars, fit_md=%d chars, sources=%d chars",
        len(jd_text),
        len(fit_assessment_md),
        len(fetched_sources),
    )

    system_prompt = prompts.render(
        "research_brief",
        jd=jd_text,
        fetched_sources=fetched_sources,
        fit_assessment_md=fit_assessment_md,
        profile_block=profile_block,
    )

    user_msg = (
        "Analyze the source materials and job description above. "
        "Call the record_research_brief tool with a specific, grounded research brief. "
        "Every claim must be traceable to the provided sources. "
        "If sources are thin or absent, say so explicitly — do not fabricate."
    )

    brief: ResearchBrief = llm.structured_call(
        MODEL,
        system_prompt,
        user_msg,
        ResearchBrief,
        temperature=TEMPERATURE,
        max_tokens=MAX_TOKENS,
        logger=logger,
    )

    _write_json(brief, run_dir)
    _write_markdown(brief, state.company, state.role, run_dir)

    update_stage(run_dir, "research_brief", status="complete", model=MODEL)
    logger.info("Stage 2 complete. Output: 02_research_brief.{json,md}")

    return brief


def _write_json(brief: ResearchBrief, run_dir: Path) -> None:
    (run_dir / "02_research_brief.json").write_text(
        json.dumps(brief.model_dump(), indent=2, ensure_ascii=False), encoding="utf-8"
    )


def _write_markdown(brief: ResearchBrief, company: str, role: str, run_dir: Path) -> None:
    (run_dir / "02_research_brief.md").write_text(
        _render_markdown(brief, company, role), encoding="utf-8"
    )


def _render_markdown(brief: ResearchBrief, company: str, role: str) -> str:
    lines: list[str] = [
        f"# Research Brief: {company} - {role}",
        "",
        "## Company overview",
        "",
        brief.company_overview.strip(),
        "",
        "## Product and market",
        "",
        brief.product_and_market.strip(),
        "",
    ]

    if brief.recent_signals:
        lines += ["## Recent signals", ""]
        for sig in brief.recent_signals:
            lines.append(f"- {sig}")
        lines.append("")

    if brief.team_context:
        lines += ["## Team context", "", brief.team_context.strip(), ""]

    if brief.likely_pain_points:
        lines += ["## Likely pain points", ""]
        for pt in brief.likely_pain_points:
            lines.append(f"- {pt}")
        lines.append("")

    if brief.talking_points:
        lines += ["## Talking points", ""]
        for tp in brief.talking_points:
            lines.append(f"- {tp}")
        lines.append("")

    if brief.questions_to_ask:
        lines += ["## Questions to ask", ""]
        for q in brief.questions_to_ask:
            lines.append(f"- {q}")
        lines.append("")

    if brief.sources_used:
        lines += ["## Sources used", ""]
        for s in brief.sources_used:
            lines.append(f"- {s}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
