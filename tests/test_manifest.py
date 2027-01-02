"""Tests for the manifest of the integration."""

import json
from pathlib import Path
import tomllib

from packaging.requirements import Requirement
import pytest

import custom_components.emt_madrid

MANIFEST = Path(custom_components.emt_madrid.__file__).parent / "manifest.json"
PROJECT = Path(__file__).parent.parent / "pyproject.toml"


@pytest.mark.parametrize(
    ("version", "allowed"),
    [("1.1.2", False), ("2.0.0", True), ("2.9.0", True), ("3.0.0", False)],
)
def test_only_version_2_of_the_library_is_allowed(version: str, allowed: bool) -> None:
    """A new major version could break the installations already published."""
    [library] = json.loads(MANIFEST.read_text(encoding="utf-8"))["requirements"]
    assert Requirement(library).specifier.contains(version) is allowed


def test_the_project_has_the_version_of_the_manifest() -> None:
    """Home Assistant shows one of them and the development tools the other."""
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    project = tomllib.loads(PROJECT.read_text(encoding="utf-8"))["project"]
    assert manifest["version"] == project["version"]
