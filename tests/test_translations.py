"""Tests for the texts of the integration."""

import json
from pathlib import Path
from typing import Any

import custom_components.emt_madrid

TRANSLATIONS = Path(custom_components.emt_madrid.__file__).parent / "translations"


def keys(texts: dict[str, Any], prefix: str = "") -> set[str]:
    """Return the path of every text."""
    return {
        path
        for name, value in texts.items()
        for path in (
            keys(value, f"{prefix}{name}.")
            if isinstance(value, dict)
            else {f"{prefix}{name}"}
        )
    }


def test_spanish_has_the_same_texts_as_english() -> None:
    """A missing text would appear in English in the middle of the UI."""
    english, spanish = (
        json.loads((TRANSLATIONS / f"{language}.json").read_text(encoding="utf-8"))
        for language in ("en", "es")
    )
    assert keys(english) == keys(spanish)
