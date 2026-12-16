#!/usr/bin/env bash
# Commits the desktop app's files, pushes, and points the release tag at the
# new commit so GitHub builds it. Only client/, the workflows, app/, installer/
# and .gitignore go in; nothing else you have changed does.
#   bash client/release.sh                    tag v0.2.0
#   bash client/release.sh v0.3.0 "message"
set -euo pipefail
cd "$(dirname "$0")/.."
tag="${1:-v0.2.0}"; msg="${2:-desktop app $tag}"
git add .gitignore client .github/workflows app installer tests/test_app_bootstrap.py
git diff --cached --quiet || git commit -m "$msg"
git push
git tag -f "$tag"
git push -f origin "$tag"
echo "pushed, $tag -> $(git rev-parse --short HEAD); watch it under Actions on GitHub"
