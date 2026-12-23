# Dependencies

## Core Dependencies

| Package                  | Version    | Purpose               | Justification                                            |
| ------------------------ | ---------- | --------------------- | -------------------------------------------------------- |
| fire                     | >=0.7,<0.8 | CLI framework         | Minimal config, auto-generates help from docstrings      |
| rich                     | >=13.0.0   | Console output        | Progress bars, colored output, tables                    |
| google-api-python-client | >=2.100.0  | YouTube Data API v3   | Official Google client, required for playlist writes     |
| google-auth-oauthlib     | >=1.1.0    | OAuth2 authentication | Required for YouTube API user authorization              |
| google-auth              | >=2.23.0   | OAuth2 credentials    | Loads and refreshes cached tokens                        |
| google-auth-httplib2     | >=0.1.1    | Authorised transport  | Lets API calls go through an httplib2 proxy              |
| httplib2                 | >=0.22,<0.33 | HTTP transport        | Transport used by the Google client; proxy support       |
| PySocks                  | >=1.7.1    | API proxy routing     | Required for httplib2 to use a configured proxy          |
| tzdata                   | any        | Pacific quota reset   | Supplies timezone rules when the OS has no zone database |
| yt-dlp                   | >=2024.1.0 | Metadata extraction   | No API quota usage, handles edge cases (private/deleted) |
| pyyaml                   | >=6.0      | YAML parsing          | Standard, well-maintained, safe_load by default          |
| pydantic                 | >=2.0.0    | Config validation     | Type-safe config loading, clear error messages           |
| loguru                   | >=0.7.0    | Logging               | Clean API, --verbose flag support                        |
| tenacity                 | >=8.2.0    | Retry with backoff    | Handles API rate limits, simple decorator API            |
| python-dotenv            | >=1.0.0    | `.env` loading        | Optional Webshare proxy credentials                      |

## Development Dependencies

Declared in the `dev` dependency group, which `uv sync` installs by default.

| Package                                   | Purpose                                   |
| ----------------------------------------- | ----------------------------------------- |
| pytest, pytest-cov                        | Tests and coverage                        |
| pytest-randomly                           | Random test order, exposes shared state   |
| ruff                                      | Linting and formatting                    |
| mypy                                      | Strict type checking                      |
| types-httplib2, types-pyyaml, types-yt-dlp | Type stubs for untyped runtime packages  |

## Build

| Package             | Purpose                                                         |
| ------------------- | --------------------------------------------------------------- |
| hatchling, hatch-vcs | Build backend; version from git tags into `ytrix/__version__.py` |

## Dependency Rationale

### Why yt-dlp + YouTube API (not just one)?

- **yt-dlp** for reads: Zero API quota usage, faster for bulk operations, handles edge cases
- **YouTube API** for writes: Only way to create/modify playlists on user's channel

### Why Fire over Click/Typer?

- Fire auto-generates CLI from class methods with no decorators
- Docstrings become help text automatically
- Simpler code, fewer lines

### Why PyYAML over ruamel.yaml?

- Simpler API, well-maintained
- Don't need round-trip comment preservation
- Standard library feel

### Why Pydantic over dataclasses for config?

- Better validation error messages
- Handles nested structures (OAuthConfig within Config)
- Type coercion built-in

### Why Loguru over stdlib logging?

- Zero-config setup with sensible defaults
- Cleaner API (no getLogger boilerplate)
- Better formatting and colorization out of the box
- Easy verbose/debug toggle with `logger.remove()`/`logger.add()`

### Why tenacity over Huey/Celery/custom retry?

- Simple decorator-based API (`@retry`)
- Built-in exponential backoff with jitter
- No external services (Redis, RabbitMQ)
- Popular (>5k GitHub stars), well-maintained
- Perfect for CLI tools with API rate limits
