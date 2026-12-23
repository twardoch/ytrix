---
title: Command Reference
nav_order: 4
---

# Command Reference

## Global Flags

These flags apply to every command:

| Flag                  | Description                                   |
| --------------------- | --------------------------------------------- |
| `--verbose`           | Enable debug logging                          |
| `--json-output`       | Output results as JSON (for scripting)        |
| `--throttle MS`       | Milliseconds between API calls (default: 200) |
| `--project NAME`      | Force a specific configured project           |
| `--quota-group GROUP` | Restrict project selection to a quota group   |
| `--quiet`             | Suppress non-essential output                 |

Use `--no-dedup`, `--nodedup` or `--dedup=False` to turn off a boolean option. Options can precede the command. Global short flags take precedence, so `-t` sets the throttle and `-v` enables verbose output. Use `--title` or `--video` for command options. Unknown flags, surplus arguments, a standalone `-` and custom Fire separators stop the command before it runs. Project and group names and IDs keep their literal spelling, including `None`. Use `None` to leave a title or optional output path unset. For example, `plist2mlist PLabc False True None private` keeps the source title and creates a private copy if needed.

## Utility Commands

```bash
ytrix version          # Show installed version
ytrix config           # Show config status and setup guide
ytrix quota_status     # Current quota usage
ytrix quota_status --all-projects   # All projects
ytrix cache_stats      # Disk cache statistics
ytrix cache_clear      # Clear all cached data
ytrix journal_status   # Batch operation progress
ytrix projects         # Show configured projects and quota
ytrix projects_add NAME    # Add a project to config.toml interactively
ytrix projects_auth        # Use the same selection as ordinary API calls
ytrix projects_auth NAME   # Request fresh consent for a specific project
ytrix projects_select NAME # Make a project the active one
ytrix gcp_init ID          # Create a GCP project with the YouTube API enabled
ytrix gcp_clone ID SUFFIX  # Copy labels, billing link, services and service accounts
ytrix gcp_inventory ID     # Show what a GCP project contains
ytrix gcp_guide ID         # OAuth setup steps for a project
```

`config` shows the active token path and hides credentials in the parsed settings. In JSON mode, `config_content` is a string containing the redacted settings as JSON. Invalid TOML produces an error without file contents.

`--json-output quota_status --all-projects` includes persisted daily usage in `projects[].quota_used`. The top-level `used` counts only the current session.

With one named project and `[oauth]`, `projects_select` warns that unflagged commands still use `[oauth]`. JSON includes the same message in `warning`.

`gcp_init` and `gcp_clone` return a `failed` list in JSON. If any requested step fails, `success` is false. After project creation, check `project_created`, `billing_linked` and `youtube_enabled` for initialization or `labels_copied`, `enabled_services` and `created_service_accounts` for a clone. Malformed gcloud responses count as failed steps. A partial failure leaves successful changes in place. The Firebase filter skips only account IDs of the form `firebase-adminsdk-` followed by a lowercase alphanumeric suffix. It copies custom IDs such as `firebase-adminsdkbackup`.

## List Playlists

```bash
ytrix ls                            # Your playlists
ytrix ls --count                    # Include video counts (slower)
ytrix ls --user @handle             # Another channel's playlists
ytrix ls --user UCxxxxxx            # By channel ID
ytrix ls --user @handle --urls      # URLs only (pipe to file)
ytrix --json-output ls              # JSON format
ytrix --json-output ls --urls       # {"count": 1, "playlists": [{"url": "..."}]}
```

## Copy Commands

### Copy one external playlist

```bash
ytrix plist2mlist PLAYLIST_URL_OR_ID
ytrix plist2mlist PLxxxxxx --dry-run         # Preview without creating
ytrix plist2mlist PLxxxxxx --no-dedup        # Skip duplicate check
ytrix plist2mlist PLxxxxxx --privacy unlisted
```

Copy commands avoid automatic retries of creates and inserts after a lost response. Check YouTube before repeating the command.

Single and batch copies compare distinct source video IDs. Order and repeated IDs do not affect the match. A target with every source ID counts as exact, even with extra videos, so ytrix skips it. If the best match contains at least 75% of the IDs but lacks some, ytrix adds the missing ones. Below 75%, ytrix creates a playlist.

### Merge multiple playlists into one

```bash
# playlists.txt: one URL or ID per line
ytrix plists2mlist playlists.txt
```

### Batch copy playlists one-to-one

```bash
ytrix plists2mlists playlists.txt
ytrix plists2mlists playlists.txt --dry-run   # Preview
ytrix plists2mlists playlists.txt --resume    # Resume after interruption
```

The first occurrence of each source playlist ID wins, even if different URLs point to it. New copies preserve repeated videos. Partial matches add each missing video ID once. On resume, ytrix reads the target through the API and adds only missing occurrences.

Temporary failures, authorization errors and initially unavailable sources remain in the journal. Resume (`-r`) finishes any missing matching decisions. Invalid lines appear in `input_errors` alongside valid tasks. If no line can be parsed, the journal stays untouched. If every source fails to load, a fresh batch preserves an unfinished journal. Otherwise it records the failures for resume. The batch summary counts permanently skipped videos in `videos_skipped`. Each JSON task lists its `skipped_video_ids`. An uncertain creation or a missing saved target requires [manual review](errors.md#batch-operation-failed-mid-way) before `--resume --retry-uncertain` can create another copy.

### Split a playlist by channel or year

```bash
ytrix plist2mlists PLxxxxxx --by=channel
ytrix plist2mlists PLxxxxxx --by=year
ytrix plist2mlists PLxxxxxx --by=channel --dry-run
```

## YAML Export / Import

```bash
# Export all your playlists
ytrix mlists2yaml                    # Metadata only
ytrix mlists2yaml --details          # Include video details

# Apply YAML edits back
ytrix yaml2mlists playlists.yaml --dry-run   # Preview
ytrix yaml2mlists playlists.yaml             # Apply

# Single playlist
ytrix mlist2yaml PLxxxxxx -o playlist.yaml
ytrix yaml2mlist playlist.yaml
```

`mlists2yaml --details` and `mlist2yaml` use the authenticated API for current membership. Allow one quota unit per page of up to 50 items for each playlist, including one request for an empty playlist, in addition to metadata reads. If any read fails, the output file stays untouched.

### YAML Format

```yaml
playlists:
  - id: PLxxxxxx
    title: "My Playlist"
    description: "About this playlist"
    privacy: public        # public | unlisted | private
    videos:                # only with --details
      - id: dQw4w9WgXcQ
        title: "Video Title"
        channel: "Channel Name"
        position: 0
```

Supply each playlist ID once, with only the fields you want to edit. Repeating a playlist ID rejects the entire file before any writes. Omitted title, description, privacy and videos stay unchanged. A blank `videos:`, `null`, `false` or any other non-list value rejects the file before any edits. Use `videos: []` to remove every item.

Visibility follows the order `private`, `unlisted`, `public`. Imports restrict visibility before editing videos. They widen it last, checking the final membership against any supplied list first.

List order determines playback order, including repeated IDs. A dry run shows additions, removals and any final reorder. Import adds missing copies first, then removes surplus items and moves the remaining items into order.

After a timeout or server error, ytrix rereads membership once. If it cannot confirm the requested occurrence, it reports the video ID without resending the insert. Check YouTube for a delayed addition before rerunning the import. If any addition fails, earlier successful edits remain, and removals and reordering for that playlist are skipped. JSON reports `applied: false`, `videos_failed`, `error` and any `removals_skipped`.

## Subtitle / Transcript Extraction

```bash
ytrix plist2info PLxxxxxx
ytrix plist2info PLxxxxxx --output ./transcripts
ytrix plist2info PLxxxxxx --delay 1.0     # Slower to avoid rate limits
ytrix plists2info playlists.txt           # Multiple playlists
```

`--parallel=None` keeps automatic parallel processing based on the proxy setting.

Output structure:

```
output_folder/Playlist_Title/
  001_Video_Title.en.srt      # Subtitle file
  001_Video_Title.en.md       # Markdown transcript
  playlist.yaml               # Playlist and video metadata
```

## Error Recovery

With `--project NAME`, a quota or rate limit stops the batch. Repeat the flag with `--resume` to keep using that project.

**Rate limits (429)**. Without `--project`, batch copies can switch to an available project in the same group. If rotation stops, wait for the cooldown and use `--resume`.

**Quota exhaustion (403)**: Resets at midnight Pacific Time. Resume with:

```bash
ytrix plists2mlists playlists.txt --resume
```

**Review progress**:

```bash
ytrix journal_status
```
