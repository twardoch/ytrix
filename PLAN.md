# ytrix plan

Scope: copy, split, merge and edit YouTube playlists from the command line, reading through yt-dlp (no quota) and writing through the YouTube Data API.

## Architecture

- `ytrix/__main__.py` assembles `YtrixCLI` from the command groups in `ytrix/cli/`.
- `extractor.py` and `info.py` read through yt-dlp; `api.py` writes through the API; `auth.py` owns the OAuth flow.
- `projects.py` picks the GCP project. It switches only inside one `quota_group`: Google's terms (III.D.1.c) forbid using several projects to get round the quota for one purpose.
- `journal.py` persists batch progress for `--resume`.

## Next

### 1. Protect unfinished batches

Starting a new `plists2mlists` batch without `--resume` silently replaces the journal of an interrupted one. Detect pending tasks and ask for `--resume` or an explicit restart.

Test: interrupt a batch, start another without `--resume`, and assert the first journal survives.

### 2. Fewer reads

Store ETags next to cached playlists and send `If-None-Match`, so unchanged playlists are not downloaded again.

### 3. Journal and GCP conveniences

`--skip-failed`, `journal_cleanup`, and `gcp_clone --guide-oauth`. Small, independent, only if they are missed in practice.
