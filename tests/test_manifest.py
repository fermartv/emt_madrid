"""Tests for the manifest of the integration."""

import json
from pathlib import Path

from packaging.requirements import Requirement
import pytest

import custom_components.emt_madrid

MANIFEST = Path(custom_components.emt_madrid.__file__).parent / "manifest.json"


@pytest.mark.parametrize(
    ("version", "allowed"),
    [("1.1.2", False), ("2.0.0", True), ("2.9.0", True), ("3.0.0", False)],
)
def test_only_version_2_of_the_library_is_allowed(version: str, allowed: bool) -> None:
    """A new major version could break the installations already published."""
    [library] = json.loads(MANIFEST.read_text(encoding="utf-8"))["requirements"]
    assert Requirement(library).specifier.contains(version) is allowed
