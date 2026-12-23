#!/usr/bin/env bash
# this_file: publish.sh
# gitnextver commits pending changes and tags locally. Verify the wheel before pushing.
# Needs: gh logged in, UV_PUBLISH_TOKEN set.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

./test.sh
branch="$(git symbolic-ref --short HEAD)"
uvx gitnextver@1.0.6 . --push=False

tag="$(git describe --tags --exact-match)"
rm -rf dist
uv build
# Anything but a plain X.Y.Z means the build did not come from the clean tag
[[ -f "dist/ytrix-${tag#v}.tar.gz" ]] || { echo "Build does not match ${tag}" >&2; exit 1; }
./scripts/check_wheel.sh dist/*.whl "${tag#v}"

git push --atomic origin "HEAD:refs/heads/${branch}" "refs/tags/${tag}"
gh release create "${tag}" dist/* --verify-tag --generate-notes
uv publish
