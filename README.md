# ytrix

YouTube playlist management CLI. Copy playlists between channels, split by criteria, edit via YAML.

**Docs**: [docs/](https://github.com/twardoch/ytrix/tree/main/docs) | **PyPI**: https://pypi.org/project/ytrix/

## Installation

```bash
uv tool install ytrix      # or: pip install ytrix
uvx ytrix version          # or run it without installing
```

Needs Python 3.12 or newer. To work on the code, see [CONTRIBUTING.md](https://github.com/twardoch/ytrix/blob/main/CONTRIBUTING.md).

## Configuration

Run `ytrix config` to see config status and a detailed setup guide.

Create `~/.ytrix/config.toml`:

```toml
channel_id = "UCxxxxxxxxxxxxxxxxxx"  # Your YouTube channel ID

[oauth]
client_id = "your-client-id.apps.googleusercontent.com"
client_secret = "your-client-secret"
```

### Getting YouTube API Credentials

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
1. Create a project or select existing
1. Enable YouTube Data API v3
1. Create OAuth 2.0 credentials (Desktop app)
1. Download and note client_id and client_secret

The first API command opens a browser for OAuth authorization. The prompt goes to stderr. The `[oauth]` token lives in `~/.ytrix/token.json`. Named projects use `~/.ytrix/tokens/{name}.json`, including `default`. A changed client ID or a token that records insufficient scopes requires a new sign-in.

### Multi-Project Setup (For Heavy Usage)

YouTube API has a 10,000 units/day quota per project. For separate, legitimate use cases (e.g., personal vs client work), configure multiple projects:

```toml
channel_id = "UCxxxxxxxxxx"

[[projects]]
name = "personal"
client_id = "personal-client-id.apps.googleusercontent.com"
client_secret = "personal-secret"
quota_group = "personal"  # Group for context switching
priority = 0               # Lower = preferred

[[projects]]
name = "client-work"
client_id = "client-client-id.apps.googleusercontent.com"
client_secret = "client-secret"
quota_group = "client"
priority = 0
```

`--project` takes precedence over `--quota-group`. With neither flag, several named projects enable project selection. With just one named project, `[oauth]` remains the default if present. Otherwise ytrix uses the named project.

`--project personal` pins a batch to that project. A quota or rate limit stops the batch with its journal intact. Repeat the flag when resuming with `ytrix --project personal plists2mlists playlists.txt --resume`.

Without `--project`, a batch can switch to another project in the same `quota_group` when:

- Daily quota is exhausted (403 quotaExceeded)
- A batch command is rate limited (429)

**Commands**:

```bash
ytrix projects                    # Show all projects and quota status
ytrix projects_auth               # Authenticate the usual API account
ytrix projects_auth personal      # Request fresh consent for this project
ytrix --project personal ...      # Force use specific project
ytrix --quota-group client ...    # Restrict to projects in group
```

**Important**: Do NOT use multiple projects to bypass quota limits for one use case—this violates Google's ToS. Request more quota: [Quota extension form](https://support.google.com/youtube/contact/yt_api_form).

### Quota Management

```bash
ytrix quota_status                # Show current quota usage
ytrix quota_status --all-projects # Show all projects
ytrix --json-output quota_status --all-projects  # Saved daily totals in projects[]
```

Quota costs:

- **Playlist create**: 50 units
- **Video add/remove**: 50 units each
- **Playlist update**: 51 units

A batch copy of 10 playlists with 100 videos each ≈ 50,500 units, so about five days on the default quota. `--resume` picks up where it stopped.

### Error Recovery

**Rate limits (429)**. Automatic rotation avoids rate-limited projects for 60 seconds. If no eligible project remains or the switch limit is reached, wait and run with `--resume`.

**Quota Exhaustion (403)**: Cannot retry until midnight PT. Use `--resume` to continue:

```bash
ytrix plists2mlists playlists.txt --resume
```

**Failed Operations**: The journal tracks all operations. Review status:

```bash
ytrix journal_status
```

## Global Flags

```bash
ytrix --verbose ...        # Enable debug logging
ytrix --json-output ...    # Print only JSON to stdout (for scripting)
ytrix --quiet ...          # Suppress non-essential output
ytrix --throttle 500 ...   # Slower API calls (ms between requests)
ytrix --project main ...   # Force specific project (multi-project setup)
ytrix --quota-group prod   # Restrict project selection to a quota group
ytrix version              # Show version
ytrix config               # Show config status and setup guide
ytrix ls                   # List your playlists
ytrix cache_stats          # Show cache statistics
ytrix cache_clear          # Clear all cached data
ytrix journal_status       # Show batch operation progress
ytrix projects             # Show configured projects and quota
ytrix <command> --help     # Help for any command
```

## Usage

### List your playlists

```bash
ytrix ls                      # Show all your playlists
ytrix ls --count              # Include video counts (slower)
ytrix --json-output ls        # JSON format for scripting
ytrix --json-output ls --urls # JSON with one url field per playlist
```

### List another channel's playlists

```bash
ytrix ls --user @channelhandle           # By handle
ytrix ls --user UCxxxxxx                 # By channel ID
ytrix ls --user @channelhandle --urls    # URLs only (pipe to file)
```

### Copy external playlist to your channel

```bash
ytrix plist2mlist https://www.youtube.com/playlist?list=PLxxxxxx
ytrix plist2mlist PLxxxxxx --dry-run    # Preview without creating
ytrix plist2mlist PLxxxxxx --no-dedup   # Skip duplicate check
ytrix plist2mlist PLxxxxxx --privacy unlisted  # public, unlisted, private
```

Matching uses distinct source video IDs. If a target contains them all, ytrix skips the copy even if the target has extra videos. If the best match contains at least 75% but less than 100%, ytrix adds the missing videos. Below 75%, it creates a new playlist. `--no-dedup` always requests a new copy.

### Merge multiple playlists

```bash
# playlists.txt contains one URL or ID per line
ytrix plists2mlist playlists.txt
```

### Batch copy playlists one-to-one

```bash
ytrix plists2mlists playlists.txt
ytrix plists2mlists playlists.txt --dry-run   # Preview without creating
ytrix plists2mlists playlists.txt --resume    # Resume interrupted batch
```

Features:

- **Matching** uses the same rules as a single copy. An update adds each missing video ID once.
- **Recovery**. Each source ID is copied once. Resume checks the target for missing occurrences, including repeated videos. Unavailable sources and temporary failures stay in the journal. A fresh batch replaces an unfinished journal only if at least one source loads. Only explicit video rejections count as skips. Playlist and authorization errors keep the task for retry. Invalid input lines are reported separately.
- **Interrupted creation or missing target**. Resume shows title matches for uncertain creations and reports missing target IDs. Check the original account before using `--resume --retry-uncertain`. See [batch recovery](docs/errors.md#batch-operation-failed-mid-way).

### Split playlist by channel or year

```bash
ytrix plist2mlists https://youtube.com/playlist?list=PLxxx --by=channel
ytrix plist2mlists PLxxx --by=year
ytrix plist2mlists PLxxx --by=channel --dry-run  # Preview without creating
```

### Export all your playlists to YAML

```bash
ytrix mlists2yaml                    # Playlist metadata only
ytrix mlists2yaml --details          # Include video details
```

### Apply YAML edits to your playlists

```bash
ytrix yaml2mlists my_playlists.yaml --dry-run  # Preview changes
ytrix yaml2mlists my_playlists.yaml            # Apply changes
```

Use each playlist ID only once per file. A duplicate stops the import before any writes. Omitted fields stay unchanged. A `videos` list sets the exact order and number of copies. Only `videos: []` empties a playlist. A blank or non-list value stops the entire import before any writes. Failed additions prevent removals. After an uncertain insert, ytrix checks YouTube once. If it cannot confirm the new copy, check the playlist before rerunning the import. It restricts visibility first and widens it only after membership edits succeed.

Detailed and single-playlist exports read current membership from YouTube at one quota unit per page of up to 50 items per playlist. A failed read aborts the export. Preview edits before importing, since a saved list can become stale.

### Export single playlist to YAML

```bash
ytrix mlist2yaml PLxxxxxx -o playlist.yaml
```

### Apply edits to single playlist

```bash
ytrix yaml2mlist playlist.yaml
```

### Extract playlist info with subtitles

```bash
ytrix plist2info PLxxxxxx                         # Extract single playlist
ytrix plist2info PLxxxxxx --output ./transcripts  # Custom output directory
ytrix plist2info PLxxxxxx --delay 1.0             # Slower to avoid rate limits
```

Creates a folder structure:

```
output_folder/Playlist_Title/
  001_Video_Title.en.srt      # Subtitle file
  001_Video_Title.en.md       # Markdown transcript
  playlist.yaml               # Playlist and video metadata
```

The `playlist.yaml` includes duration info:

```yaml
id: PLxxxxxx
title: "Playlist Title"
video_count: 10
total_duration: 3600          # Total seconds
total_duration_formatted: "1:00:00"
videos:
  001_Video_Title:
    id: abc123
    duration: 360             # Video seconds
    duration_formatted: "6:00"
    ...
```

### Extract info from multiple playlists

```bash
ytrix plists2info playlists.txt                   # Process all playlists
ytrix plists2info playlists.txt --output ./info   # Custom output directory
```

## Terminology

- **plist**: Any YouTube playlist
- **mlist**: Playlist on your channel ("my list")

## YAML Format

```yaml
playlists:
  - id: PLxxxxxx
    title: "My Playlist"
    description: "About this playlist"
    privacy: public  # public, unlisted, private
    videos:  # only with --details
      - id: dQw4w9WgXcQ
        title: "Video Title"
        channel: "Channel Name"
        position: 0
```

## Dependencies

- YouTube Data API v3 (OAuth2 for writes)
- yt-dlp (metadata extraction, no API quota)

## License

MIT
