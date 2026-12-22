"""The agent's instructions live in the .md files beside this one. Edit those to change how it behaves."""

import re
from functools import lru_cache
from pathlib import Path

from .. import helplines

HERE = Path(__file__).parent


@lru_cache
def load(name: str) -> str:
    return (HERE / f"{name}.md").read_text(encoding="utf-8").strip()


def tagged(name: str, body: str) -> str:
    body = re.sub(r"<\s*/?\s*\w+\s*/?\s*>", "", body)  # so the text can't close its own tag or open another
    return f"<{name}>\n{body}\n</{name}>"


def core(agent_name: str) -> str:
    return load("persona").replace("{agent_name}", agent_name) + "\n\n" + load("methods")


def about(profile: dict) -> str:
    labels = (("name", "Name"), ("pronouns", "Pronouns"), ("reason", "What brings them here"))
    lines = [f"{label}: {profile[key]}" for key, label in labels if profile.get(key)]
    return tagged("about_them", "\n".join(lines) or "Nothing yet.")


def risk(level: str, country: str | None) -> str | None:
    if level == "crisis":
        return load("crisis").replace("{helplines}", helplines.spoken(country))
    return load("concern") if level == "concern" else None
