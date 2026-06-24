"""Tests for Pydantic models."""

import pytest
from pipeline.models import Profile, Identity, Role, Achievement, Skill, Story


def _minimal_profile_data() -> dict:
    return {
        "identity": {
            "name": "Test User",
            "current_title": "SE",
            "years_experience": 3,
            "positioning_statement": "A concise positioning statement.",
            "target_roles": ["Solutions Engineer"],
            "target_industries": ["SaaS"],
        },
        "experience": [
            {
                "company": "Acme",
                "title": "SE",
                "start": "2021-01",
                "end": "present",
                "summary": "Did things.",
            }
        ],
        "technical_skills": [{"name": "Python", "depth": "working"}],
        "domain_skills": [{"name": "Discovery", "depth": "deep"}],
        "stories": [],
        "career_narrative": "My narrative.",
    }


def test_profile_valid():
    data = _minimal_profile_data()
    profile = Profile.model_validate(data)
    assert profile.identity.name == "Test User"
    assert len(profile.experience) == 1
    assert profile.experience[0].company == "Acme"


def test_profile_invalid_depth():
    data = _minimal_profile_data()
    data["technical_skills"][0]["depth"] = "master"  # not a valid Depth
    with pytest.raises(Exception):
        Profile.model_validate(data)


def test_achievement_defaults():
    ach = Achievement(description="Did something.")
    assert ach.impact is None
    assert ach.skills == []
    assert ach.story_ready is False
    assert ach.tags == []
