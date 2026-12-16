#!/usr/bin/env bash
# Commits the desktop app's files, pushes, and points the release tag at the
# new commit so GitHub builds it. Only client/, the workflows, app/, installer/
# and .gitignore go in; nothing else you have changed does.
#   bash client/release.sh                    the version in client/package.json, again
#   bash client/release.sh v0.3.0 "message"  a new version: package.json is set to it
set -euo pipefail
cd "$(dirname "$0")/.."
tag="${1:-v$(node -p "require('./client/package.json').version")}"; msg="${2:-desktop app $tag}"
# the app's version is the tag's, here as on GitHub (v0.2.2 -> 0.2.2)
npm --prefix client version "${tag#v}" --no-git-tag-version --allow-same-version > /dev/null
git add .gitignore client .github/workflows app installer tests/test_app_bootstrap.py
git diff --cached --quiet || git commit -m "$msg"
git push
git tag -f "$tag"
git push -f origin "$tag"
echo "pushed, $tag -> $(git rev-parse --short HEAD); watch it under Actions on GitHub"
