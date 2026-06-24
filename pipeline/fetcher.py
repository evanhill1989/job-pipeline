"""URL fetcher for Stage 2. Reads urls.txt, fetches HTML, extracts markdown via trafilatura."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from pathlib import Path

import httpx
import trafilatura
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_fixed

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
TIMEOUT = 15.0
MIN_CHARS = 200


def parse_urls(urls_path: Path) -> list[str]:
    """Parse urls.txt — one URL per line, # comments stripped."""
    if not urls_path.exists():
        return []
    lines = urls_path.read_text(encoding="utf-8").splitlines()
    return [l.strip() for l in lines if l.strip() and not l.strip().startswith("#")]


@retry(
    retry=retry_if_exception_type(httpx.TransportError),
    wait=wait_fixed(2),
    stop=stop_after_attempt(2),
    reraise=True,
)
def _get(url: str) -> str:
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
        r = client.get(url, headers={"User-Agent": USER_AGENT})
        r.raise_for_status()
        return r.text


def _safe_hostname(url: str) -> str:
    try:
        host = httpx.URL(url).host
    except Exception:
        host = "unknown"
    host = re.sub(r"^www\.", "", host)
    return re.sub(r"[^\w.-]", "_", host)


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def fetch_all(run_dir: Path, logger: logging.Logger) -> list[Path]:
    """
    Fetch all URLs from inputs/urls.txt, extract readable content, write to inputs/fetched/.
    Returns list of written file paths. Never raises — failures are logged and stubbed.
    """
    urls_path = run_dir / "inputs" / "urls.txt"
    urls = parse_urls(urls_path)

    if not urls:
        logger.info("No URLs to fetch (urls.txt absent or empty)")
        return []

    fetched_dir = run_dir / "inputs" / "fetched"
    fetched_dir.mkdir(exist_ok=True)

    written: list[Path] = []

    for i, url in enumerate(urls, 1):
        host = _safe_hostname(url)
        out_path = fetched_dir / f"{i:02d}_{host}.md"

        try:
            html = _get(url)
            content = trafilatura.extract(
                html,
                output_format="markdown",
                include_links=False,
                include_images=False,
            ) or ""
            chars = len(content)
            low_yield = chars < MIN_CHARS
            if low_yield:
                logger.warning("Low-yield fetch %s: %d chars", url, chars)
            else:
                logger.info("Fetched %s: %d chars -> %s", url, chars, out_path.name)
            header = (
                f"---\n"
                f"source_url: {url}\n"
                f"fetched_at: {_now_iso()}\n"
                f"chars: {chars}\n"
                f"low_yield: {str(low_yield).lower()}\n"
                f"---\n\n"
            )
            out_path.write_text(header + content, encoding="utf-8")
        except Exception as exc:
            logger.warning("Failed to fetch %s: %s", url, exc)
            stub = (
                f"---\n"
                f"source_url: {url}\n"
                f"fetched_at: {_now_iso()}\n"
                f"chars: 0\n"
                f"error: {exc}\n"
                f"---\n\n"
                f"[Fetch failed: {exc}]\n"
            )
            out_path.write_text(stub, encoding="utf-8")

        written.append(out_path)

    return written


def load_fetched_sources(run_dir: Path) -> str:
    """
    Load all files from inputs/fetched/ into a single prompt-ready string.
    Returns a placeholder if no files exist.
    """
    fetched_dir = run_dir / "inputs" / "fetched"
    if not fetched_dir.exists():
        return "No external source materials were provided. Work from the job description only."

    files = sorted(fetched_dir.glob("*.md"))
    if not files:
        return "No external source materials were provided. Work from the job description only."

    parts: list[str] = []
    for f in files:
        text = f.read_text(encoding="utf-8")
        url = f.name
        body = text

        # Strip YAML frontmatter and extract source_url
        if text.startswith("---"):
            end = text.find("---", 3)
            if end > 0:
                fm = text[3:end]
                for line in fm.splitlines():
                    if line.startswith("source_url:"):
                        url = line.split(":", 1)[1].strip()
                        break
                body = text[end + 3 :].strip()

        parts.append(f"### Source: {url}\n\n{body}")

    return "\n\n---\n\n".join(parts)
