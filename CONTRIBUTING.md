# Contributing to ytrix

## Setup

```bash
git clone https://github.com/twardoch/ytrix.git
cd ytrix
uv sync
```

## Checks

```bash
./test.sh                # Everything CI runs: lint, format, types, tests, smoke test
./test.sh --integration  # Also call real YouTube services

uv run pytest            # Tests only
uv run ruff check --fix . && uv run ruff format .
uv run mypy ytrix
```

Tests run with a temporary `HOME`, and fail if they try to open an OAuth browser tab or a network connection. Patch names where they are looked up, e.g. `ytrix.cli.listing.load_config`.

Coverage must stay at or above the `fail_under` threshold in `pyproject.toml`.

## Versioning and releases

The version comes from git tags through hatch-vcs. It is written to `ytrix/__version__.py` at build time; that file is gitignored, so never edit or commit it.

`./publish.sh` runs the checks, tags the next version with `gitnextver`, builds from that tag, creates the GitHub release and uploads to PyPI. It commits everything pending, so start from a clean `main`.

## Before submitting

1. `./test.sh` passes
1. New behaviour has tests
1. `CHANGELOG.md` is updated for user-visible changes
