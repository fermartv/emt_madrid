#!/bin/bash
set -e

# Install the local library in editable mode so local changes are
# reflected in the container with just a restart (no PyPI publish needed).
pip install --quiet --no-cache-dir -e /mnt/EMTMadrid

exec /init
