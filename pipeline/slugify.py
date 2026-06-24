import re
from datetime import date
from pathlib import Path


def slugify(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_]+", "-", text)
    text = re.sub(r"-+", "-", text)
    return text.strip("-")


def make_run_slug(company: str, role: str, date_str: str | None = None) -> str:
    if date_str is None:
        date_str = date.today().isoformat()
    return f"{slugify(company)}-{slugify(role)}-{date_str}"


def unique_slug(runs_dir: Path, base_slug: str) -> str:
    if not (runs_dir / base_slug).exists():
        return base_slug
    i = 2
    while (runs_dir / f"{base_slug}-{i}").exists():
        i += 1
    return f"{base_slug}-{i}"
