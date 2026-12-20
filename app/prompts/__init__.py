"""Prompts are files with a version. A new prompt is a new folder; going back is one line in .env."""
from pathlib import Path
from string import Template

_ROOT = Path(__file__).parent


def load_prompt(kind: str, version: str, name: str) -> Template:
    path = _ROOT / kind / version / name
    if not path.exists():
        raise FileNotFoundError(f"Prompt not found: {kind}/{version}/{name} (check PROMPT_VERSION in .env)")
    return Template(path.read_text(encoding="utf-8"))
