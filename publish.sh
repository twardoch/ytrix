#!/usr/bin/env bash
# publish.sh: check, tag the next version, build that exact tag, release and upload it.
# gitnextver commits all pending changes, then tags and pushes the current branch.
# Needs: gh logged in, UV_PUBLISH_TOKEN set.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

./test.sh
uvx gitnextver@latest .

tag="$(git describe --tags --exact-match)"
rm -rf dist
uv build
# Anything but a plain X.Y.Z means the build did not come from the clean tag
[[ -f "dist/ytrix-${tag#v}.tar.gz" ]] || { echo "Build does not match ${tag}" >&2; exit 1; }

gh release create "${tag}" dist/* --verify-tag --generate-notes
uv publish
