"""Profile loader, validator, and prompt renderer."""

from __future__ import annotations

from pathlib import Path

import yaml

from pipeline.models import Identity, Profile, Role, Skill, Story

_SECTION_NAMES = frozenset(
    [
        "identity",
        "identity_positioning",
        "experience",
        "experience_top3",
        "technical_skills",
        "domain_skills",
        "stories",
        "career_narrative",
        "certifications",
        "education",
    ]
)

# Rough chars-per-token estimate (conservative for English prose)
_CHARS_PER_TOKEN = 4
TOKEN_WARN_THRESHOLD = 6_000


def load(path: Path | str | None = None) -> Profile:
    """Load and validate profile.yaml. Raises FileNotFoundError or ValidationError."""
    from pipeline import config

    resolved = Path(path) if path else config.PROFILE_PATH
    if not resolved.exists():
        raise FileNotFoundError(f"Profile not found: {resolved}")
    with open(resolved, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return Profile.model_validate(data)


def estimate_tokens(text: str) -> int:
    return len(text) // _CHARS_PER_TOKEN


# ---------------------------------------------------------------------------
# Render helpers
# ---------------------------------------------------------------------------

def _clean(text: str) -> str:
    return text.strip()


def _render_identity(identity: Identity) -> str:
    lines = [
        "## Identity",
        f"**Name:** {identity.name}",
        f"**Title:** {identity.current_title}",
        f"**Years Experience:** {identity.years_experience}",
    ]
    if identity.location:
        lines.append(f"**Location:** {identity.location}")
    lines += [
        f"**Target Roles:** {', '.join(identity.target_roles)}",
        f"**Target Industries:** {', '.join(identity.target_industries)}",
    ]
    if identity.target_company_size:
        lines.append(f"**Target Company Size:** {', '.join(identity.target_company_size)}")
    if identity.deal_breakers:
        lines.append(f"**Deal Breakers:** {', '.join(identity.deal_breakers)}")
    lines += [
        "",
        "**Positioning Statement:**",
        _clean(identity.positioning_statement),
    ]
    return "\n".join(lines)


def _render_identity_positioning(identity: Identity) -> str:
    return "## Positioning Statement\n\n" + _clean(identity.positioning_statement)


def _render_role(role: Role) -> str:
    lines = [
        f"### {role.title} at {role.company} ({role.start} – {role.end})",
        _clean(role.summary),
    ]
    if role.achievements:
        lines.append("\n**Achievements:**")
        for ach in role.achievements:
            lines.append(f"\n▸ {_clean(ach.description)}")
            if ach.impact:
                lines.append(f"  *Impact:* {_clean(ach.impact)}")
            if ach.skills:
                lines.append(f"  *Skills:* {', '.join(ach.skills)}")
    return "\n".join(lines)


def _render_experience(roles: list[Role]) -> str:
    parts = ["## Experience"]
    for role in roles:
        parts.append(_render_role(role))
    return "\n\n".join(parts)


def _render_skills(heading: str, skills: list[Skill]) -> str:
    lines = [f"## {heading}"]
    for skill in skills:
        note_part = f": {_clean(skill.notes)}" if skill.notes else ""
        lines.append(f"- **{skill.name}** ({skill.depth}){note_part}")
    return "\n".join(lines)


def _render_story(story: Story) -> str:
    lines = [
        f"### Tag: {story.tag}",
        f"**Situation:** {_clean(story.situation)}",
        f"**Task:** {_clean(story.task)}",
        f"**Action:** {_clean(story.action)}",
        f"**Result:** {_clean(story.result)}",
    ]
    if story.skills_demonstrated:
        lines.append(f"**Skills:** {', '.join(story.skills_demonstrated)}")
    return "\n".join(lines)


def _render_stories(stories: list[Story]) -> str:
    parts = ["## STAR Stories"]
    for story in stories:
        parts.append(_render_story(story))
    return "\n\n".join(parts)


def _render_career_narrative(narrative: str) -> str:
    return "## Career Narrative\n\n" + _clean(narrative)


def _render_certifications(certs: list[dict]) -> str:
    if not certs:
        return ""
    lines = ["## Certifications"]
    for cert in certs:
        name = cert.get("name", "")
        issuer = cert.get("issuer", "")
        date = cert.get("date", "")
        lines.append(f"- {name} — {issuer} ({date})")
    return "\n".join(lines)


def _render_education(edu: list[dict]) -> str:
    if not edu:
        return ""
    lines = ["## Education"]
    for entry in edu:
        degree = entry.get("degree", "")
        institution = entry.get("institution", "")
        year = entry.get("year", "")
        year_str = f" ({year})" if year else ""
        lines.append(f"- {degree} — {institution}{year_str}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Public render function
# ---------------------------------------------------------------------------

def render_for_prompt(profile: Profile, sections: list[str]) -> str:
    """
    Render selected profile sections as markdown for prompt injection.

    Recognized section names:
      identity              Full identity block
      identity_positioning  Positioning statement only
      experience            All roles with full achievements
      experience_top3       First three roles with full achievements
      technical_skills      Technical skills list
      domain_skills         Domain skills list
      stories               All STAR stories
      career_narrative      Career narrative paragraph
      certifications        Certifications list
      education             Education list
    """
    parts: list[str] = []

    for section in sections:
        if section == "identity":
            parts.append(_render_identity(profile.identity))
        elif section == "identity_positioning":
            parts.append(_render_identity_positioning(profile.identity))
        elif section == "experience":
            parts.append(_render_experience(profile.experience))
        elif section == "experience_top3":
            parts.append(_render_experience(profile.experience[:3]))
        elif section == "technical_skills":
            parts.append(_render_skills("Technical Skills", profile.technical_skills))
        elif section == "domain_skills":
            parts.append(_render_skills("Domain Skills", profile.domain_skills))
        elif section == "stories":
            parts.append(_render_stories(profile.stories))
        elif section == "career_narrative":
            parts.append(_render_career_narrative(profile.career_narrative))
        elif section == "certifications":
            rendered = _render_certifications(profile.certifications)
            if rendered:
                parts.append(rendered)
        elif section == "education":
            rendered = _render_education(profile.education)
            if rendered:
                parts.append(rendered)
        else:
            raise ValueError(f"Unknown profile section: {section!r}. Valid: {sorted(_SECTION_NAMES)}")

    return "\n\n---\n\n".join(parts)
