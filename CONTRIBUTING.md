# Contributing to ytrix

## Setup

```bash
git clone https://github.com/twardoch/ytrix.git
cd ytrix
uv sync
```

## Checks

```bash
./test.sh                # Lint, format, types, tests, checkout smoke test
./test.sh --integration  # Also call real YouTube services
uv build
./scripts/check_wheel.sh dist/*.whl  # Verify the installed wheel as CI does

uv run pytest            # Tests only
uv run ruff check --fix . && uv run ruff format .
uv run mypy ytrix
```

Tests run with a temporary `HOME`, and fail if they try to open an OAuth browser tab or a network connection. Patch names where they are looked up, e.g. `ytrix.cli.listing.load_config`.

Coverage must stay at or above the `fail_under` threshold in `pyproject.toml`.

## Versioning and releases

The version comes from git tags through hatch-vcs. It is written to `ytrix/__version__.py` at build time; that file is gitignored, so never edit or commit it.

Start on a clean `main` tracking `origin/main`. Commit and push your work first. `./publish.sh` fetches the branch and tags, then checks that HEAD matches its upstream. After the tests pass, the script reuses the highest `vX.Y.Z` tag on that commit, so retrying a failed build keeps the same version. If none exists, `gitnextver` tags the commit locally without pulling, committing or pushing. The build starts only if both HEAD and the reported tag point to the tested commit.

Before pushing the branch and tag, the script installs the wheel in a temporary environment outside the checkout. It compares the installed package and CLI versions with the tag and checks the setup guide, typing marker, licence file and metadata. A failed check leaves the tag local. A successful push is followed by GitHub release creation and upload to PyPI.

## Before submitting

1. `./test.sh` passes
1. New behaviour has tests
1. `CHANGELOG.md` is updated for user-visible changes
