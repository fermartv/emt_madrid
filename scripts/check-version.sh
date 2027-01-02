#!/bin/sh
# Check that a tag matches the version of the integration.
#
# Usage: scripts/check-version.sh TAG
set -eu

cd "$(dirname "$0")/.."
TAG=$1
STATUS=0

check() {
  if [ "$2" != "$TAG" ]; then
    echo "::error::Tag $TAG does not match version $2 of $1"
    STATUS=1
  fi
}

MANIFEST=$(jq -er '.version' custom_components/emt_madrid/manifest.json)
PROJECT=$(python3 -c "import tomllib; print(tomllib.load(open('pyproject.toml', 'rb'))['project']['version'])")
check manifest.json "$MANIFEST"
check pyproject.toml "$PROJECT"
exit "$STATUS"
