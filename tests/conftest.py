"""Test configuration for the EMT Madrid integration tests."""

from pathlib import Path

import homeassistant.components

# Make the custom integration importable as homeassistant.components.emt_madrid,
# the same namespace HA uses at runtime for custom components.
homeassistant.components.__path__.append(
    str(Path(__file__).resolve().parent.parent / "custom_components")
)
