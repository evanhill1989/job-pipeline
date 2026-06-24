from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Shared
# ---------------------------------------------------------------------------

Depth = Literal["awareness", "working", "deep", "expert"]
StageStatus = Literal["pending", "running", "complete", "failed"]


# ---------------------------------------------------------------------------
# Profile models  (§5.2)
# ---------------------------------------------------------------------------

class Achievement(BaseModel):
    description: str
    impact: str | None = None
    skills: list[str] = []
    story_ready: bool = False
    tags: list[str] = []


class Role(BaseModel):
    company: str
    title: str
    start: str   # YYYY-MM
    end: str     # YYYY-MM or "present"
    summary: str
    achievements: list[Achievement] = []


class Skill(BaseModel):
    name: str
    depth: Depth
    notes: str | None = None


class Story(BaseModel):
    tag: str
    situation: str
    task: str
    action: str
    result: str
    skills_demonstrated: list[str] = []


class Identity(BaseModel):
    name: str
    current_title: str
    years_experience: int
    location: str | None = None
    positioning_statement: str
    target_roles: list[str]
    target_industries: list[str]
    target_company_size: list[str] = []
    deal_breakers: list[str] = []


class Profile(BaseModel):
    identity: Identity
    experience: list[Role]
    technical_skills: list[Skill]
    domain_skills: list[Skill]
    stories: list[Story]
    certifications: list[dict] = []
    education: list[dict] = []
    career_narrative: str


# ---------------------------------------------------------------------------
# Stage 1 — Fit Assessment  (§6.1)
# ---------------------------------------------------------------------------

class FitItem(BaseModel):
    point: str
    evidence: str
    severity: Literal["low", "medium", "high"] = "medium"


class FitAssessment(BaseModel):
    """Structured fit assessment for a candidate against a job description."""

    role_summary: str
    candidate_fit_summary: str
    overall_recommendation: Literal["strong_apply", "apply", "stretch", "skip"]
    confidence: Literal["low", "medium", "high"]
    strengths: list[FitItem] = Field(min_length=1)
    gaps: list[FitItem] = []
    flags: list[FitItem] = []
    keyword_targets: list[str] = Field(min_length=1)
    central_themes: list[str] = Field(min_length=1)


# ---------------------------------------------------------------------------
# Stage 2 — Research Brief  (§6.2)
# ---------------------------------------------------------------------------

class ResearchBrief(BaseModel):
    """Company and role research brief for interview preparation."""

    company_overview: str
    product_and_market: str
    recent_signals: list[str] = []
    team_context: str | None = None
    likely_pain_points: list[str] = []
    talking_points: list[str] = []
    questions_to_ask: list[str] = []
    sources_used: list[str] = []


# ---------------------------------------------------------------------------
# Stage 3 — Resume Spec  (§6.3)
# ---------------------------------------------------------------------------

class BulletDirective(BaseModel):
    role_company: str
    current_text: str | None = None
    action: Literal["add", "rewrite", "promote", "demote", "cut"]
    new_text: str | None = None
    rationale: str


class ResumeSpec(BaseModel):
    """Directives for tailoring the resume to a specific job description."""

    summary_statement_direction: str
    section_order: list[str]
    role_ordering_notes: str | None = None
    bullet_directives: list[BulletDirective] = []
    keyword_targets: list[str] = []
    keyword_placement_guidance: str
    cuts: list[str] = []
    length_target: str


# ---------------------------------------------------------------------------
# Stage 5 — Interview Prep  (§6.5)
# ---------------------------------------------------------------------------

class LikelyQuestion(BaseModel):
    question: str
    category: Literal["technical", "behavioral", "role_specific", "company_fit"]
    why_likely: str
    suggested_story_tag: str | None = None
    prep_notes: str


class GapPrep(BaseModel):
    gap: str
    framing: str
    pivot: str


class InterviewPrep(BaseModel):
    """Tactical interview preparation brief."""

    likely_questions: list[LikelyQuestion] = []
    questions_to_ask: list[str] = []
    gap_prep: list[GapPrep] = []
    technical_topics_to_review: list[str] = []
    forty_eight_hour_plan: str


# ---------------------------------------------------------------------------
# Run state  (§7.2)
# ---------------------------------------------------------------------------

from datetime import datetime


class StageState(BaseModel):
    status: StageStatus = "pending"
    completed_at: datetime | None = None
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    error: str | None = None


def _default_stages() -> dict[str, StageState]:
    return {
        "fit_assessment": StageState(),
        "research_brief": StageState(),
        "resume_spec": StageState(),
        "cover_letter": StageState(),
        "interview_prep": StageState(),
    }


class RunState(BaseModel):
    run_slug: str
    created_at: datetime
    company: str
    role: str
    jd_path: str = "inputs/jd.txt"
    urls_path: str | None = None
    stages: dict[str, StageState] = Field(default_factory=_default_stages)
    checkpoint_acknowledged: bool = False
