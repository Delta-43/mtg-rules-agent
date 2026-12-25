#!/usr/bin/env bash
# Pins every Python dependency (with hashes) from the two requirements.in files.
# Pass --upgrade to move to the newest versions. Needs uv: https://docs.astral.sh/uv/
set -euo pipefail
cd "$(dirname "$0")/.."
for dir in server server/rules_mcp; do
  (cd "${dir}" && uv pip compile --quiet --generate-hashes --universal \
    --python-version 3.14 "$@" requirements.in -o requirements.txt)
done
