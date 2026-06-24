from pathlib import Path
from dotenv import load_dotenv
import os

load_dotenv()

ANTHROPIC_API_KEY: str | None = os.getenv("ANTHROPIC_API_KEY")
PROFILE_PATH: Path = Path(os.getenv("PROFILE_PATH", "profile.yaml"))
RUNS_DIR: Path = Path(os.getenv("RUNS_DIR", "runs"))
