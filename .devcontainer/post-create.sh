#!/usr/bin/env bash
set -euo pipefail

# Install project dependencies once the project has a pyproject.toml
if [ -f pyproject.toml ]; then
  uv sync
fi

# gh credentials persist in a volume; if already logged in, let git use them for HTTPS pushes
if gh auth status >/dev/null 2>&1; then
  gh auth setup-git
fi
