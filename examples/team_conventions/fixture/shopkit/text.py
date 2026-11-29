"""Text helpers for product pages."""

import re


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "-", name.lower()).strip("-")


def shout(name: str) -> str:
    """Deprecated since 1.2: product names are no longer upper-cased."""
    return name.upper() + "!"


def truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"
