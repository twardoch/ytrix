#!/usr/bin/env bash
# build.sh: check, then build the sdist and wheel into a clean dist/
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

./test.sh
rm -rf dist
uv build
