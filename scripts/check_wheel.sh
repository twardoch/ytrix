#!/usr/bin/env bash
# this_file: scripts/check_wheel.sh
set -euo pipefail

if [[ $# -lt 1 || $# -gt 2 || $1 != *.whl || ! -f $1 ]]; then
  echo "Usage: $0 WHEEL [VERSION]" >&2
  exit 2
fi
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
unset PYTHONPATH
uv venv "$work/venv"
uv pip install --python "$work/venv/bin/python" "$1"

cd "$work"
export HOME="$work"
venv/bin/python -I - "${2:-}" <<'PY'
import sys
from importlib.metadata import distribution
from pathlib import Path
from subprocess import check_output

import ytrix

dist = distribution("ytrix")
version = dist.version
expected = sys.argv[1] or version
assert version == expected, f"Installed {version}, expected {expected}"
assert ytrix.__version__ == version != "0.0.0.dev0", "Missing or incorrect generated version"
assert dist.metadata.get("License-Expression"), "Missing License-Expression metadata"
assert "LICENSE" in dist.metadata.get_all("License-File", []), "Missing License-File metadata"
for name in ("ytrix/SETUP.txt", "ytrix/py.typed", f"ytrix-{version}.dist-info/licenses/LICENSE"):
    assert dist.locate_file(name).is_file(), f"Missing {name}"
output = check_output([Path(sys.executable).with_name("ytrix"), "version"], text=True)
assert f"ytrix {version}" in output.splitlines(), f"Unexpected CLI output: {output!r}"
print(f"Verified ytrix {version}")
PY
