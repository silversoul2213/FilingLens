"""Versioned prompt files as package data, hashed for traceability.

Prompts live in ``agents/prompts/`` with the version in the filename
(``answer_v1.md``). Callers log ``prompt_hash(...)`` per model call so a prompt
change is visible in traces even before Langfuse wiring lands.
"""

from __future__ import annotations

from functools import lru_cache
from hashlib import sha256
from importlib import resources


@lru_cache
def load_prompt(name: str) -> str:
    """Read ``agents/prompts/{name}.md`` once per process."""
    return (resources.files("agents.prompts") / f"{name}.md").read_text(
        encoding="utf-8"
    )


def prompt_hash(text: str) -> str:
    """Short stable fingerprint of a prompt, safe to log."""
    return sha256(text.encode("utf-8")).hexdigest()[:12]
