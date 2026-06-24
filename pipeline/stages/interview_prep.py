"""Stage 5: Interview Prep Brief — questions, STAR story mapping, gap prep, 48-hour plan."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from pipeline import llm, prompts
from pipeline.models import InterviewPrep, RunState
from pipeline.profile import Profile, render_for_prompt
from pipeline.state import update_stage

MODEL = "claude-sonnet-4-6"
TEMPERATURE = 0.4
MAX_TOKENS = 8192

# Full profile including STAR stories (§5.4 Stage 5)
PROFILE_SECTIONS = [
    "identity",
    "experience",
    "technical_skills",
    "domain_skills",
    "stories",
    "career_narrative",
]


def run(
    state: RunState,
    run_dir: Path,
    profile: Profile,
    logger: logging.Logger,
) -> InterviewPrep:
    """Load all context, produce a tactical interview prep brief."""
    logger.info("Stage 5: Interview Prep starting (model=%s)", MODEL)

    jd_text = (run_dir / state.jd_path).read_text(encoding="utf-8").strip()
    fit_assessment_md = (run_dir / "01_fit_assessment.md").read_text(encoding="utf-8")
    research_brief_md = (run_dir / "02_research_brief.md").read_text(encoding="utf-8")
    profile_block = render_for_prompt(profile, PROFILE_SECTIONS)

    system_prompt = prompts.render(
        "interview_prep",
        jd=jd_text,
        fit_assessment_md=fit_assessment_md,
        research_brief_md=research_brief_md,
        profile_block=profile_block,
    )

    user_msg = (
        "Produce a tactical interview prep brief using the record_interview_prep tool. "
        "Generate 10-15 likely questions specific to this role and company. "
        "Map STAR stories by tag where applicable. "
        "Gap prep must include both an honest framing and a strength pivot. "
        "The 48-hour plan should be concrete and prioritized."
    )

    prep: InterviewPrep = llm.structured_call(
        MODEL,
        system_prompt,
        user_msg,
        InterviewPrep,
        temperature=TEMPERATURE,
        max_tokens=MAX_TOKENS,
        logger=logger,
    )

    _write_json(prep, run_dir)
    _write_markdown(prep, state.company, state.role, run_dir)

    update_stage(run_dir, "interview_prep", status="complete", model=MODEL)
    logger.info("Stage 5 complete. Output: 05_interview_prep.{json,md}")

    return prep


def _write_json(prep: InterviewPrep, run_dir: Path) -> None:
    (run_dir / "05_interview_prep.json").write_text(
        json.dumps(prep.model_dump(), indent=2, ensure_ascii=False), encoding="utf-8"
    )


def _write_markdown(prep: InterviewPrep, company: str, role: str, run_dir: Path) -> None:
    (run_dir / "05_interview_prep.md").write_text(
        _render_markdown(prep, company, role), encoding="utf-8"
    )


def _render_markdown(prep: InterviewPrep, company: str, role: str) -> str:
    lines: list[str] = [f"# Interview Prep: {company} - {role}", ""]

    if prep.likely_questions:
        lines += ["## Likely questions", ""]
        # Group by category
        by_cat: dict[str, list] = {}
        for q in prep.likely_questions:
            by_cat.setdefault(q.category, []).append(q)

        cat_order = ["technical", "behavioral", "role_specific", "company_fit"]
        for cat in cat_order:
            qs = by_cat.get(cat, [])
            if not qs:
                continue
            lines += [f"### {cat.replace('_', ' ').title()}", ""]
            for q in qs:
                lines.append(f"**Q: {q.question}**")
                lines.append(f"- *Why likely:* {q.why_likely}")
                if q.suggested_story_tag:
                    lines.append(f"- *Story to use:* `{q.suggested_story_tag}`")
                lines.append(f"- *Prep notes:* {q.prep_notes}")
                lines.append("")

    if prep.questions_to_ask:
        lines += ["## Questions to ask the interviewer", ""]
        for q in prep.questions_to_ask:
            lines.append(f"- {q}")
        lines.append("")

    if prep.gap_prep:
        lines += ["## Gap preparation", ""]
        for gp in prep.gap_prep:
            lines += [
                f"### {gp.gap}",
                f"**Frame it as:** {gp.framing}",
                f"**Pivot to:** {gp.pivot}",
                "",
            ]

    if prep.technical_topics_to_review:
        lines += ["## Technical topics to review", ""]
        for t in prep.technical_topics_to_review:
            lines.append(f"- {t}")
        lines.append("")

    if prep.forty_eight_hour_plan:
        lines += [
            "## 48-hour plan",
            "",
            prep.forty_eight_hour_plan.strip(),
            "",
        ]

    return "\n".join(lines).rstrip() + "\n"
