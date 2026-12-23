# ytrix plan

Scope: copy, split, merge and edit YouTube playlists from the command line, reading through yt-dlp (no quota) and writing through the YouTube Data API.

## Architecture

- `ytrix/__main__.py` assembles `YtrixCLI` from the command groups in `ytrix/cli/`.
- `extractor.py` and `info.py` read through yt-dlp; `api.py` writes through the API; `auth.py` owns the OAuth flow.
- `projects.py` picks the GCP project. It switches only inside one `quota_group`: Google's terms (III.D.1.c) forbid using several projects to get round the quota for one purpose.
- `journal.py` persists batch progress for `--resume`.

## Next

### 1. Dry run without side effects

`plists2mlists --dry-run` writes its preview to `journal.json`, so it replaces the journal of an interrupted batch, which then cannot be resumed. Build the preview in memory. Likewise, warn before a new batch replaces an unfinished one.

Test: interrupt a batch, run a dry run, resume, and assert the original playlist is completed.

### 2. Fewer reads

Store ETags next to cached playlists and send `If-None-Match`, so unchanged playlists are not downloaded again.

### 3. Journal and GCP conveniences

`--skip-failed`, `journal_cleanup`, and `gcp_clone --guide-oauth`. Small, independent, only if they are missed in practice.
