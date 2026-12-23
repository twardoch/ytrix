# Changelog

All notable changes to this project will be documented in this file.

## [1.0.8] - 2026-12-23

### Fixed

- YAML imports preserve omitted fields and reject duplicate playlist IDs or non-list `videos` values before editing any playlist. Only `videos: []` empties a playlist.
- Detailed YAML exports read current membership through the API and abort on a failed read. Imports check uncertain inserts once and report unconfirmed video IDs without resending them. Visibility widens only after successful edits. Failed additions prevent removals.
- A single named project works on its own. If `[oauth]` is also present, `projects_select` warns that it remains the default. Usage stays separate.
- A failed quota save warns without repeating successful writes. Quota state and batch journals are replaced atomically. Corrupt journals block replacement.
- Options work before the command and global short flags retain priority. Project names, groups and IDs keep their spelling. `--parallel=None` selects automatic mode and a positional `None` title keeps the source title. Stray separators and surplus arguments stop execution before writes.
- `--json-output` prints exactly one JSON document to stdout. Results were printed twice, and `gcp_clone` and `projects_add` mixed in human-readable text.
- `plists2mlists` copies each source once, resumes missing video occurrences, reports skipped IDs and keeps unfinished tasks. Dry runs preserve the journal.
- Batch copies report invalid lines and retain extraction and playlist access failures. Only explicit video rejections are skipped. A fresh batch preserves unfinished work if every source fails to load. Resume records the latest extraction error and finishes interrupted matching.
- The HTTP client no longer resends writes after a disconnect. If creation was interrupted, resume lists matching titles for you to check. Use `--retry-uncertain` to create a new copy after an uncertain creation or a 404 on the saved target.
- `--project` pins the batch to one account and stops it on quota or rate limits. Automatic rotation skips exhausted or cooling projects.
- `gcp_clone` and `gcp_init` list failed steps and successful resources in JSON. Malformed responses count as failures. Cloning keeps custom accounts such as `firebase-adminsdkbackup`.
- Indented comments in playlist files are ignored, and parallel extraction reports every failed video.
- `projects` and `quota_status --all-projects` show real usage. API calls were never counted per project; list calls and position updates were not counted at all.
- `config` shows the active token path, hides nested and multiline credentials and proxy passwords, and withholds invalid TOML. Password aliases, proxy URL characters and invalid settings no longer expose credentials in output or parse errors.
- `projects_add` validates the complete UTF-8 configuration before replacing it privately. Inline project arrays are left untouched.
- Named projects, including `default`, have separate tokens. Client ID changes and insufficient stored scopes trigger sign-in. Bare `projects_auth` follows API account selection and `projects_auth NAME` requests fresh consent. Existing tokens become owner-only on load and replacements are atomic.
- OAuth prompts go to stderr. JSON output includes saved usage for `quota_status --all-projects` and URL entries for `ls --urls`.
- If the `WEBSHARE_*` variables are set, YouTube API calls now really go through that proxy, for legacy and named projects alike, and stop if it is unusable. They used to connect directly without saying so.
- The CLI starts on systems without a timezone database.
- `--no-dedup` and `--nodedup` request a new copy. Unknown flags stop commands before playlist changes. The guide now explains the inclusive 75% threshold and matches with extra target videos.
- CI and publishing verify the installed wheel outside the checkout. Publishing requires a clean checkout matching upstream and reuses the tested commit’s release tag after a failed build.
- `plist2mlist --dry-run` works without a config file.
- `plist2info --video` recognises already downloaded videos whose titles contain dots.
- Transcripts and `playlist.yaml` include the upload date.
- The permission error names the real command, `ytrix projects_auth`.

### Changed

- The CLI is split into command groups in `ytrix/cli/`; `ytrix.__main__` only assembles them. Existing command names are unchanged.
- OAuth loading is shared in `ytrix/auth.py`, and token files are created with mode `0600`.
- hatch-vcs writes the version to the gitignored `ytrix/__version__.py` (was `_version.py`).
- Development dependencies are a dependency group: use `uv sync` instead of `pip install -e ".[dev]"`.
- Tests run in isolation from the real `~/.ytrix`, OAuth and the network. CI covers Python 3.12 to 3.14 and enforces coverage.
- Strict mypy passes; docstrings and annotations are linted.

### Removed

- The standalone command line in `ytrix/gcptrix.py`, which duplicated `gcp_init`, `gcp_clone` and `gcp_inventory`. It was the only code that copied IAM policies; `gcp_clone` never did, and its help no longer says so.
- Unused helpers for batch metadata, quota, cache, dashboard, throttling and YAML diffs.
- `install.sh`, `TASKS.md` (a copy of `PLAN.md`), and agent and editor state.

## [1.0.1] to [1.0.7]

### Added

- **CI workflow** (`.github/workflows/ci.yml`): lint, format check, mypy, and pytest on Python 3.12 and 3.13; Jekyll docs deployment to GitHub Pages
- **Jekyll docs site** (`docs/`): setup guide (OAuth2 walkthrough), `config.toml` schema reference, multi-project quota management guide, full command reference
- **Test fix**: `test_batch_video_metadata_when_more_than_50_ids_then_chunks` corrected to use `return_value` chain for mock setup, avoiding spurious call-count increments

______________________________________________________________________

- **Phase 10: ToS-Compliant Architecture & UX Improvements**
  - **Batch video metadata fetch** via `batch_video_metadata()` with 50-ID chunking
  - **Credential prompts** now use Rich `Prompt.ask()` with masked client secret input
  - **yt-dlp rate limiting configuration** to avoid 429 errors:
    - `YtdlpRateLimitConfig` dataclass with configurable sleep intervals
    - Default: 5-10s between requests, 10s before subtitle downloads
    - `configure_ytdlp_rate_limits()` for runtime configuration
    - `get_ytdlp_base_opts()` centralized options builder
    - Based on yt-dlp community guidance: 10-20s delays avoid bot detection
  - **Structured error handling** with `ErrorCategory` enum and `classify_error()`:
    - Categories: RATE_LIMITED, QUOTA_EXCEEDED, NOT_FOUND, PERMISSION_DENIED, INVALID_REQUEST, SERVER_ERROR, NETWORK_ERROR, UNKNOWN
    - `APIError` dataclass with message, category, retryability, and user action guidance
    - `_is_retryable_error()` now uses `classify_error()` for consistent behavior
  - **GCP project initialization**: `gcp_init <project-name>` command to create and configure new GCP projects
  - **Shared test fixtures** in `tests/conftest.py`:
    - `make_http_error()` helper for creating mock HttpErrors
    - `quota_exceeded_error`, `rate_limit_error`, `not_found_error` fixtures
    - `mock_youtube_client` fixture with pre-configured method chains
    - `mock_ytdlp_info`, `mock_ytdlp_playlist_info` fixtures
  - **Quota estimation**: `estimate_copy_cost()` and `can_afford_operation()` in quota.py
  - **Multi-project context switching** (Phase 9):
    - Support for `[[projects]]` array in config.toml for multiple GCP projects
    - Per-project OAuth token storage in ~/.ytrix/tokens/{project_name}.json
    - `projects` command to list configured projects and quota status
    - `projects_auth <name>` command to authenticate specific project
    - `projects_select <name>` command to select active project
    - `--project` flag to force specific project on any command
    - Automatic quota tracking with daily reset at midnight Pacific Time
    - State persistence in ~/.ytrix/quota_state.json
  - Quota exhaustion guidance now includes the YouTube API quota extension request form
  - `--subtitle-delay` CLI flag for configuring subtitle download delays

### Changed

- Subtitle throttler base delay increased from 200ms to 1000ms for better rate limit avoidance
- 386+ tests total with improved coverage
- README multi-project guidance now emphasizes ToS-compliant context switching and quota extensions

## [1.2.0] - 2026-01-13

### Added

- **Duration formatting in info output** (Phase 8.1):
  - `format_duration(seconds)` helper function converts seconds to HH:MM:SS or MM:SS
  - `VideoInfo.to_dict()` now includes `duration_formatted` field
  - `PlaylistInfo.to_dict()` now includes `total_duration` (seconds) and `total_duration_formatted`
  - 10 new tests for duration formatting
- **Playlist info extraction** (Phase 8):
  - `plist2info`: Extract single playlist with video info and subtitles
  - `plists2info`: Batch extraction from text file of playlist URLs
  - Downloads subtitles (manual and automatic) in SRT/VTT format
  - Converts subtitles to plain text transcripts
  - Generates markdown files with YAML frontmatter
  - Output folder structure: `{playlist_name}/{video_title}.{lang}.md`
  - 29 new tests in test_info.py
- **Quota tracking** (Phase 7.4):
  - `quota_status`: View session quota usage
  - `QuotaTracker` class for actual units consumed per API call
  - Time until quota reset (midnight PT) in error messages
  - Warns when approaching daily limit (>80% consumed)
- `journal_status` CLI command to view batch operation progress
  - Shows summary counts by status (pending, completed, failed, skipped)
  - Displays details of failed tasks with error messages
  - `--clear` flag to delete the journal
  - `--pending-only` flag to show only incomplete tasks
  - JSON output support with `--json-output`
- Git-tag-based semantic versioning via hatch-vcs
- `plist2mlist --title` flag for custom playlist titles
- `plist2mlist --privacy` flag (public, unlisted, private)
- `plists2mlist --privacy` flag (public, unlisted, private)
- **Request throttling**: `--throttle` flag to set delay between API writes (default 200ms)
  - Helps avoid 429 rate limit errors on batch operations
  - Set to 0 to disable throttling
- **Smart throttling for yt-dlp operations** (info extraction and extractor):
  - Adaptive backoff: automatically increases delay on rate limit errors
  - Retry logic: up to 5 retries with exponential backoff (2-60s)
  - Jitter: randomized delays to avoid thundering herd
  - Graceful recovery: delay gradually decreases after successful requests
  - Subtitle downloads: 3 retries with backoff for 429 errors
  - Video delay: configurable pause between video processing (default 0.5s)
  - Progress summary: reports success/failure counts at completion
  - `--delay` flag for `plist2info` and `plists2info` commands
  - 17 new tests for throttling

### Changed

- Version is now derived from git tags (e.g., `v1.2.0`)
- 321 tests with 79% coverage
- Subtitle downloads now use adaptive throttling with Retry-After awareness and higher retry count
- Added type ignore comments for tenacity decorators (mypy compatibility)
- **API quota optimization**: Read operations now use yt-dlp first, falling back to API only for private playlists
  - `ls --count`: Uses yt-dlp for video counts (saves ~1 quota unit per playlist)
  - `mlists2yaml --details`: Uses yt-dlp for video lists
  - `mlist2yaml`: Uses yt-dlp for video lists, API only for metadata (privacy status)
- **Improved retry strategy**: 10 attempts with up to 300s backoff (was 5/60s)
  - 429 rate limits: Retried with exponential backoff, auto-increases throttle delay
  - 403 quotaExceeded: Stops immediately (daily quota, no retry possible)
  - 5xx server errors: Retried with backoff

## [1.0.0] - 2026-01-12

### Added

- **Cache system**: SQLite-based cache at ~/.ytrix/cache.db
  - Caches yt-dlp reads (playlists, videos, channel playlists)
  - TTL-based expiration (1h playlists, 24h videos)
  - New `cache_stats` command to show cache statistics
  - New `cache_clear` command to clear cached data
- **Batch operations with journaling**:
  - New `plists2mlists` command for batch one-to-one playlist copying
  - `--resume` flag to continue interrupted operations
  - JSON journal at ~/.ytrix/journal.json for cross-session persistence
- **Deduplication**: `plist2mlist --dedup` flag (default: True)
  - Exact match (100% same videos): skip creation
  - Partial match (>75%): update existing playlist
  - No match: create new playlist
- **Retry with backoff**: tenacity-based exponential backoff for API rate limits
- **Quota estimation**: Helpers for estimating API quota usage
- 70 new tests (197 total):
  - test_cache.py: 14 tests
  - test_dedup.py: 17 tests
  - test_journal.py: 20 tests
  - test_quota.py: 19 tests

### Changed

- `plist2mlist` now checks for existing duplicates before creating playlists

## [0.1.13] - 2026-01-12

### Added

- `--user` flag for `ls` command to list playlists from any YouTube channel
- `--urls` flag for `ls` command for piping URLs to plists2mlist
- Tests for new ls flags (5 new tests, 127 total)

### Changed

- Migrated yt-dlp integration from subprocess to native Python API (YoutubeDL class)
- Improved reliability and error handling in metadata extraction

## [0.1.12] - 2025-01-12

### Added

- Author and maintainer info in pyproject.toml
- Project URLs (homepage, repository, issues) in pyproject.toml
- MIT LICENSE file

## [0.1.11] - 2025-01-12

### Added

- `config` command to show configuration status and detailed setup guide
- Bundled SETUP.txt with step-by-step YouTube API OAuth setup instructions
- Tests for config command (5 new tests)

## [0.1.9] - 2025-01-12

### Added

- CLI command existence and docstring smoke tests
- Consolidated TODO.md with completion summary

### Changed

- Updated TASKS.md success criteria with actual metrics (112 tests, 86% coverage)

## [0.1.8] - 2025-01-12

### Added

- `--count` flag for `ls` command to show video counts per playlist
- Tests for `ls` empty playlist list and config error handling

## [0.1.7] - 2025-01-12

### Fixed

- `yaml2mlist` now returns JSON output (was ignoring return value)

### Changed

- Updated TASKS.md and TODO.md to reflect all 9 commands and --json-output

## [0.1.6] - 2025-01-12

### Added

- `--dry-run` flag for `plist2mlists` command (preview splits before creating)
- Documentation for `ls` command in README

### Fixed

- mypy strict mode type error in `plist2mlists`

## [0.1.5] - 2025-01-12

### Added

- `ls` command to list all your playlists
- `--json-output` support for `yaml2mlists` command

### Changed

- Test coverage files (.coverage, htmlcov/) added to .gitignore

## [0.1.4] - 2025-01-12

### Added

- `--json-output` support for `plist2mlists` command
- `--json-output` support for `mlist2yaml` command
- Error case tests for input validation (6 new tests)

## [0.1.3] - 2025-01-12

### Added

- `py.typed` marker for PEP 561 type stub compliance
- Usage examples in CLI help output (--help)

### Fixed

- mypy strict mode compliance (10 type errors fixed)

## [0.1.2] - 2025-01-12

### Added

- `version` command to display ytrix version
- `--dry-run` flag for `plist2mlist` and `plists2mlist` commands
- Duplicate video detection in `plists2mlist` (auto-skips duplicates)
- Package exports: `InvalidPlaylistError`, `Playlist`, `Video` now importable from `ytrix`
- Tests for logging module (4 new tests)

### Documentation

- README updated with global flags section (--verbose, --json-output, version)

## [0.1.1] - 2025-01-12

### Added

- `--json-output` flag for machine-readable JSON output (plist2mlist, mlists2yaml)
- Input validation for playlist URLs/IDs with clear error messages
- Integration tests for yt-dlp extraction (auto-skipped if yt-dlp not installed)

### Changed

- `extract_playlist_id()` now raises `InvalidPlaylistError` for invalid input

## [0.1.0] - 2025-01-12

### Added

- Initial release of ytrix CLI
- `plist2mlist`: Copy external playlist to your channel
- `plists2mlist`: Merge multiple playlists from text file
- `plist2mlists`: Split playlist by channel or year
- `mlists2yaml`: Export all your playlists to YAML
- `yaml2mlists`: Apply YAML edits to your playlists
- `mlist2yaml`: Export single playlist to YAML
- `yaml2mlist`: Apply YAML edits to single playlist
- OAuth2 authentication with token caching
- yt-dlp integration for quota-free metadata extraction
- YAML-based playlist editing workflow
- Progress bars for long operations
- `--dry-run` flag for preview before applying changes
