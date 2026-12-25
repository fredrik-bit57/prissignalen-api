"""Gives products their tags. Every tag that can be used, and what gives it, is in tags.toml."""

import tomllib
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

TAGS: dict[str, dict] = tomllib.loads(Path(__file__).with_name("tags.toml").read_text(encoding="utf-8"))


def _words(text: str) -> str:
    """Plain words with a space around each, so that looking for one never finds part of another."""
    letters = unicodedata.normalize("NFKD", text).lower()
    letters = "".join(c for c in letters if not unicodedata.combining(c))
    return f" {' '.join(''.join(c if c.isalnum() else ' ' for c in letters).split())} "


def tags_for(name: str, category: str, urls: set[str]) -> list[str]:
    """The ids of the product's tags, in the order of tags.toml."""
    title = _words(name)
    sections = {part for url in urls for part in urlsplit(url).path.split("/")}

    def fits(tag: dict) -> bool:
        if tag["category"] != category or any(_words(word) in title for word in tag.get("except", [])):
            return False
        if "words" not in tag and "sections" not in tag:
            return True
        return any(_words(word) in title for word in tag.get("words", [])) or not sections.isdisjoint(tag.get("sections", []))

    return [tag_id for tag_id, tag in TAGS.items() if fits(tag)]


def public_tags() -> list[dict]:
    return [{"id": tag_id, "name": tag["name"]} for tag_id, tag in TAGS.items()]
