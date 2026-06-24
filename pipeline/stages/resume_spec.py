"""Stage 3: Resume Tailoring Spec — directives for editing the resume, not a rewrite."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from pipeline import llm, prompts
from pipeline.models import ResumeSpec, RunState
from pipeline.profile import Profile, render_for_prompt
from pipeline.state import update_stage

MODEL = "claude-sonnet-4-6"
TEMPERATURE = 0.2
MAX_TOKENS = 4096

PROFILE_SECTIONS = ["identity", "experience", "technical_skills", "domain_skills"]


def run(
    state: RunState,
    run_dir: Path,
    profile: Profile,
    logger: logging.Logger,
) -> ResumeSpec:
    """Load JD + fit assessment + profile, produce directive-only resume tailoring spec."""
    logger.info("Stage 3: Resume Spec starting (model=%s)", MODEL)

    jd_text = (run_dir / state.jd_path).read_text(encoding="utf-8").strip()
    fit_assessment_md = (run_dir / "01_fit_assessment.md").read_text(encoding="utf-8")
    profile_block = render_for_prompt(profile, PROFILE_SECTIONS)

    system_prompt = prompts.render(
        "resume_spec",
        jd=jd_text,
        fit_assessment_md=fit_assessment_md,
        profile_block=profile_block,
    )

    user_msg = (
        "Produce a resume tailoring directive using the record_resume_spec tool. "
        "Directives only — do not produce a rewritten resume. "
        "Each bullet directive must reference the specific role_company it applies to. "
        "When rewriting a bullet, include the original text in current_text."
    )

    spec: ResumeSpec = llm.structured_call(
        MODEL,
        system_prompt,
        user_msg,
        ResumeSpec,
        temperature=TEMPERATURE,
        max_tokens=MAX_TOKENS,
        logger=logger,
    )

    _write_json(spec, run_dir)
    _write_markdown(spec, state.company, state.role, run_dir)

    update_stage(run_dir, "resume_spec", status="complete", model=MODEL)
    logger.info("Stage 3 complete. Output: 03_resume_spec.{json,md}")

    return spec


def _write_json(spec: ResumeSpec, run_dir: Path) -> None:
    (run_dir / "03_resume_spec.json").write_text(
        json.dumps(spec.model_dump(), indent=2, ensure_ascii=False), encoding="utf-8"
    )


def _write_markdown(spec: ResumeSpec, company: str, role: str, run_dir: Path) -> None:
    (run_dir / "03_resume_spec.md").write_text(
        _render_markdown(spec, company, role), encoding="utf-8"
    )


def _render_markdown(spec: ResumeSpec, company: str, role: str) -> str:
    lines: list[str] = [
        f"# Resume Spec: {company} - {role}",
        "",
        f"**Length target:** {spec.length_target}",
        "",
        "## Summary statement direction",
        "",
        spec.summary_statement_direction.strip(),
        "",
        "## Section order",
        "",
    ]
    for i, section in enumerate(spec.section_order, 1):
        lines.append(f"{i}. {section}")
    lines.append("")

    if spec.role_ordering_notes:
        lines += ["## Role ordering notes", "", spec.role_ordering_notes.strip(), ""]

    if spec.bullet_directives:
        lines += ["## Bullet directives", ""]
        # Group by role_company
        seen: dict[str, list] = {}
        for d in spec.bullet_directives:
            seen.setdefault(d.role_company, []).append(d)

        for rc, directives in seen.items():
            lines += [f"### {rc}", ""]
            for d in directives:
                lines.append(f"**[{d.action.upper()}]**")
                if d.current_text:
                    lines.append(f"- Current: \"{d.current_text.strip()}\"")
                if d.new_text:
                    lines.append(f"- New: \"{d.new_text.strip()}\"")
                lines.append(f"- Rationale: {d.rationale.strip()}")
                lines.append("")

    if spec.keyword_targets:
        lines += [
            "## Keyword targets",
            "",
            ", ".join(spec.keyword_targets),
            "",
        ]

    lines += [
        "## Keyword placement guidance",
        "",
        spec.keyword_placement_guidance.strip(),
        "",
    ]

    if spec.cuts:
        lines += ["## Cuts", ""]
        for cut in spec.cuts:
            lines.append(f"- {cut}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
