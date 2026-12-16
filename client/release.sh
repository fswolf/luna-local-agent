#!/usr/bin/env bash
# Commits the desktop app's files, pushes, and (re)points the release tag at
# the new commit so GitHub builds again. Only client/ and the workflows are
# committed; nothing else you have changed goes in.
#   client/release.sh                 tag v0.1.0, message "desktop app update"
#   client/release.sh v0.2.0 "msg"
set -euo pipefail
cd "$(dirname "$0")/.."
tag="${1:-v0.1.0}"; msg="${2:-desktop app update}"
git add client .github/workflows
git diff --cached --quiet || git commit -m "$msg"
git push
git tag -f "$tag"
git push -f origin "$tag"
echo "pushed, $tag -> $(git rev-parse --short HEAD); watch it under Actions on GitHub"
