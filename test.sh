#!/usr/bin/env bash
# test.sh: run the same checks as CI. Pass --integration to also call real services.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

uv sync --quiet
uv run ruff check .
uv run ruff format --check .
uv run mypy ytrix
uv run pytest --cov --cov-report=term-missing
./examples/functional_smoke.sh

if [[ "${1:-}" == "--integration" ]]; then
  uv run pytest -m integration
fi
