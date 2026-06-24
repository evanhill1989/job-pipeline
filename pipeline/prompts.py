"""Prompt loader and renderer. Templates live in prompts/*.md with {{variable}} placeholders."""

from __future__ import annotations

import re
from pathlib import Path

# Resolve relative to this file so it works from any working directory.
PROMPTS_DIR = Path(__file__).parent.parent / "prompts"


def _load(rel_path: str) -> str:
    full = PROMPTS_DIR / rel_path
    if not full.exists():
        raise FileNotFoundError(f"Prompt file not found: {full}")
    return full.read_text(encoding="utf-8")


def render(name: str, **vars: str) -> str:
    """
    Load prompts/<name>.md, substitute {{persona}} with the shared persona partial,
    then substitute all remaining {{variable}} placeholders from kwargs.

    Raises ValueError if any placeholders remain unresolved after substitution.
    """
    template = _load(f"{name}.md")

    # Substitute {{persona}} first — it's a shared partial, not a caller-supplied var
    persona = _load("_shared/persona.md").strip()
    template = template.replace("{{persona}}", persona)

    # Substitute caller-supplied variables
    for key, value in vars.items():
        template = template.replace(f"{{{{{key}}}}}", str(value))

    # Detect any remaining unresolved placeholders
    remaining = re.findall(r"\{\{(\w+)\}\}", template)
    if remaining:
        raise ValueError(
            f"Unresolved placeholders in prompt '{name}': {remaining}. "
            f"Pass them as keyword arguments to render()."
        )

    return template
