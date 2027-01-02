#!/bin/bash
# Looks for credentials in the changes and messages of some commits.
# Usage: scripts/find-secrets.sh <arguments of git log that choose the commits>
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"

if ! command -v gitleaks > /dev/null; then
  echo "gitleaks is not installed. See https://github.com/gitleaks/gitleaks#installing." >&2
  exit 1
fi

commits=$(git rev-list "$@")
[ -n "$commits" ] || exit 0

status=0

# gitleaks exits with 0 when git fails, so its errors have to be looked for.
report=$(gitleaks git . --config .gitleaks.toml --no-banner --no-color --redact=100 --verbose \
  --log-opts="--diff-merges=first-parent $*" 2>&1) || status=1
if grep -qE ' (ERR|FTL) ' <<< "$report"; then
  status=1
fi
if [ "$status" -ne 0 ]; then
  echo "$report" >&2
fi

# The real values are only known in the computer of each developer. The files of other
# folders are added with: git config --add secrets.envFile <path>
env_files=$(
  find . \( -name .venv -o -name .git -o -name node_modules \) -prune -o -type f -name .env -print
  git config --get-all secrets.envFile || true
)
if [ -n "$env_files" ]; then
  changes=$(git log --patch --unified=0 --format=%B --diff-merges=first-parent \
    --text --no-color --no-ext-diff --no-textconv "$@" | tr -d '\0')
  while IFS= read -r env_file; do
    if [ ! -r "$env_file" ]; then
      echo "Cannot read $env_file, set in secrets.envFile." >&2
      status=1
      continue
    fi
    while IFS='=' read -r name value || [ -n "$name" ]; do
      value=${value%$'\r'}
      value=${value#[\"\']}
      value=${value%[\"\']}
      case $name in '' | '#'*) continue ;; esac
      # Shorter values would match by chance.
      [ "${#value}" -ge 6 ] || continue
      if grep -qF -f <(printf '%s\n' "$value") <<< "$changes"; then
        echo "The value of $name in $env_file is in the commits." >&2
        status=1
      fi
    done < "$env_file"
  done <<< "$env_files"
fi

exit "$status"
