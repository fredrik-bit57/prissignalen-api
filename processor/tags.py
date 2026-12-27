"""Gives products their tags. Every tag that can be used, and what gives it, is in tags.toml."""

import tomllib
import unicodedata
from collections.abc import Iterable
from pathlib import Path
from urllib.parse import urlsplit

TAGS: dict[str, dict] = tomllib.loads(Path(__file__).with_name("tags.toml").read_text(encoding="utf-8"))


def _words(text: str) -> str:
    """Plain words with a space around each, so that looking for one never finds part of another."""
    letters = unicodedata.normalize("NFKD", text).lower()
    letters = "".join(c for c in letters if not unicodedata.combining(c))
    return f" {' '.join(''.join(c if c.isalnum() else ' ' for c in letters).split())} "


def _suggested(tag_id: str) -> bool:
    return TAGS.get(tag_id, {}).get("suggested", tag_id in TAGS)


def tags_for(name: str, category: str, urls: set[str], given: Iterable[str] = ()) -> list[str]:
    """The ids of the product's tags, in the order of tags.toml.

    `given` is what stores say that the product is. The suggested categories among them, and what they are part of,
    take the place of our own guesses. A store can have categories of its own too, and those are not used.
    """
    known = {tag_id for tag_id in given if _suggested(tag_id)}
    for tag_id in list(known):
        while tag_id := TAGS[tag_id].get("parent"):
            known.add(tag_id)
    title = _words(name)
    sections = {part for url in urls for part in urlsplit(url).path.split("/")}

    def fits(tag: dict) -> bool:
        if tag["category"] != category or any(_words(word) in title for word in tag.get("except", [])):
            return False
        if "words" not in tag and "sections" not in tag:
            return True
        return any(_words(word) in title for word in tag.get("words", [])) or not sections.isdisjoint(tag.get("sections", []))

    return [tag_id for tag_id, tag in TAGS.items() if tag_id in known or (not (known and _suggested(tag_id)) and fits(tag))]


def public_tags() -> list[dict]:
    return [
        {"id": tag_id, "name": tag["name"]} | ({"parent": tag["parent"]} if "parent" in tag else {})
        for tag_id, tag in TAGS.items()
    ]
