#!/usr/bin/env bash
# this_file: publish.sh
# Verify the wheel before pushing the tested commit and its tag.
# Needs: gh logged in, UV_PUBLISH_TOKEN set.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

git fetch --tags origin
branch="$(git symbolic-ref --short HEAD)"
tested="$(git rev-parse HEAD)"
require_clean_checkout() {
  local changes
  changes="$(git status --porcelain --untracked-files=all)"
  if [[ -n "$changes" || "$(git rev-parse HEAD)" != "$tested" ]]; then
    echo "Expected a clean checkout at $tested" >&2
    exit 1
  fi
}

if [[ "$(git rev-parse --symbolic-full-name '@{upstream}')" != "refs/remotes/origin/$branch" ||
      "$(git rev-parse '@{upstream}')" != "$tested" ]]; then
  echo "HEAD must match its upstream origin/$branch" >&2
  exit 1
fi

require_clean_checkout
./test.sh
require_clean_checkout
release='^v[0-9]+\.[0-9]+\.[0-9]+$'
tag="$(git tag --points-at "$tested" --sort=version:refname | sed -En "/$release/p" | tail -n 1)"
if [[ -z "$tag" ]]; then
  tag="$(uvx gitnextver@1.0.6 . --commit=False --pull=False --push=False)"
fi
if [[ ! "$tag" =~ $release ||
      "$(git rev-parse --verify "refs/tags/$tag^{commit}")" != "$tested" ||
      "$(git rev-parse HEAD)" != "$tested" ]]; then
  echo "Expected a release tag and HEAD at tested commit $tested" >&2
  exit 1
fi
rm -rf dist
uv build
# Anything but a plain X.Y.Z means the build did not come from the clean tag
[[ -f "dist/ytrix-${tag#v}.tar.gz" ]] || { echo "Build does not match ${tag}" >&2; exit 1; }
./scripts/check_wheel.sh dist/*.whl "${tag#v}"

git push --atomic origin "${tested}:refs/heads/${branch}" "refs/tags/${tag}"
gh release create "${tag}" dist/* --verify-tag --generate-notes
uv publish
