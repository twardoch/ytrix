# ytrix plan

Scope: copy, split, merge and edit YouTube playlists from the command line, reading through yt-dlp (no quota) and writing through the YouTube Data API.

## Architecture

- `ytrix/__main__.py` assembles `YtrixCLI` from the command groups in `ytrix/cli/`.
- `extractor.py` and `info.py` read through yt-dlp; `api.py` writes through the API; `auth.py` owns the OAuth flow.
- `projects.py` picks the GCP project. It switches only inside one `quota_group`: Google's terms (III.D.1.c) forbid using several projects to get round the quota for one purpose.
- `journal.py` persists batch progress for `--resume`.

## Next

### 1. Batch reliability

`plists2mlists` creates a playlist, then adds videos. If quota runs out part-way, the task returns to pending without the new playlist ID, so `--resume` creates a second playlist. Store `target_playlist_id` right after creation, and on retry add only the videos that are missing. Once that is safe, retry the interrupted playlist in the same run after a project switch.

Test: exhaust quota on the third video, resume, and assert one create call and no repeated video.

### 2. Per-project usage

`ProjectManager.record_quota()` has no caller, so `quota_state.json` stays at zero and `projects` always reports a full quota. `api.record_quota` only feeds the in-memory session tracker. Feed both, and count list calls as well.

### 3. Fewer reads

Store ETags next to cached playlists and send `If-None-Match`, so unchanged playlists are not downloaded again.

### 4. Journal and GCP conveniences

`--skip-failed`, `journal_cleanup`, and `gcp_clone --guide-oauth`. Small, independent, only if they are missed in practice.
