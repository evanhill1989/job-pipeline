"""Stage 4: Cover Letter Draft — plain text output, no structured schema."""

from __future__ import annotations

import logging
from pathlib import Path

from pipeline import llm, prompts
from pipeline.models import RunState
from pipeline.profile import Profile, render_for_prompt
from pipeline.state import update_stage

# Opus 4.7 for best writing quality; temperature param is unsupported on this model.
MODEL = "claude-opus-4-7"
MAX_TOKENS = 2048

# Profile sections: identity + top 3 roles + career narrative (§5.4)
PROFILE_SECTIONS = ["identity", "experience_top3", "career_narrative"]


def run(
    state: RunState,
    run_dir: Path,
    profile: Profile,
    logger: logging.Logger,
) -> str:
    """Load JD + fit assessment + research brief + profile, produce a cover letter draft."""
    logger.info("Stage 4: Cover Letter starting (model=%s)", MODEL)

    jd_text = (run_dir / state.jd_path).read_text(encoding="utf-8").strip()
    fit_assessment_md = (run_dir / "01_fit_assessment.md").read_text(encoding="utf-8")
    research_brief_md = (run_dir / "02_research_brief.md").read_text(encoding="utf-8")
    profile_block = render_for_prompt(profile, PROFILE_SECTIONS)

    system_prompt = prompts.render(
        "cover_letter",
        jd=jd_text,
        fit_assessment_md=fit_assessment_md,
        research_brief_md=research_brief_md,
        profile_block=profile_block,
    )

    user_msg = (
        "Write the cover letter now. Respond with the cover letter text only — "
        "no preamble, no 'here is the draft' framing. "
        "Start directly with the opening line. 250-350 words."
    )

    # text_call — cover letter is plain prose, not a structured object.
    cover_letter_text: str = llm.text_call(
        MODEL,
        system_prompt,
        user_msg,
        max_tokens=MAX_TOKENS,
        logger=logger,
    )

    out_path = run_dir / "04_cover_letter.md"
    header = f"# Cover Letter: {state.company} - {state.role}\n\n"
    out_path.write_text(header + cover_letter_text.strip() + "\n", encoding="utf-8")

    update_stage(run_dir, "cover_letter", status="complete", model=MODEL)
    logger.info("Stage 4 complete. Output: 04_cover_letter.md")

    return cover_letter_text
