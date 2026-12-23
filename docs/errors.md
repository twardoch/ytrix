# ytrix Error Reference

This document catalogs all error types ytrix handles and how to resolve them.

## Error Categories

With `--project NAME`, both quota and rate limits stop the batch and preserve the journal. Repeat `--project NAME` when resuming.

### RATE_LIMITED (429)

**What it means**: YouTube is limiting request frequency.

**What ytrix does**:

- Without `--project`, batch copies switch immediately to an available project in the same group. They avoid the limited project for 60 seconds.
- If there is no available project or the switch budget is spent, the batch stops with its journal intact.

**What you can do**:

- Wait for the cooldown, then use `--resume` for a stopped batch
- Use `--throttle 1000` to slow down requests
- Add more projects to your quota group for automatic rotation

### QUOTA_EXCEEDED (403 quotaExceeded)

**What it means**: Daily API quota (10,000 units) is exhausted.

**What ytrix does**:

- Stops retrying (quota resets at midnight PT)
- Without `--project`, switches to another project in the same quota group if available
- Records progress in journal for resume

**What you can do**:

- Wait until midnight PT (use `ytrix quota_status` to see reset time)
- Use `--resume` to continue batch operations tomorrow
- Request quota increase: https://support.google.com/youtube/contact/yt_api_form
- Add more projects to your quota group

### NOT_FOUND (404)

**What it means**: Video or playlist doesn't exist or was deleted.

**What ytrix does**:

- Batch inserts skip a missing video only for `videoNotFound`. A failed insert with any other 404 keeps the task for `--resume`. If reading the saved target returns 404, check the account before [creating a replacement](#batch-operation-failed-mid-way).

**What you can do**:

- Check if the video/playlist exists
- Videos may be private, deleted, or region-locked

### PERMISSION_DENIED (403)

**What it means**: Access denied (not quota related).

**What ytrix does**:

- Batch copies stop adding to that playlist and retain the failed task in the journal.

**What you can do**:

- Check if you own the playlist you're modifying
- Run `ytrix projects_auth` for the account used by ordinary commands. Use `ytrix projects_auth NAME` to request fresh consent for a specific project.
- Verify OAuth scopes include write access

### INVALID_REQUEST (400)

**What it means**: Bad request data.

**What ytrix does**:

- Batch inserts skip explicit invalid or duplicate video IDs. Other bad requests fail the task and preserve the journal.

**What you can do**:

- Check if the video is available (not private, deleted, or restricted)
- Some videos can't be added to playlists (live streams, restricted content)

### SERVER_ERROR (5xx)

**What it means**: YouTube API is having issues.

**What ytrix does**:

- Batch copies keep the interrupted task for `--resume`. A create request may already have succeeded. Follow the [recovery steps](#batch-operation-failed-mid-way) before retrying.

**What you can do**:

- Wait - usually temporary
- Check https://status.cloud.google.com for outages

### NETWORK_ERROR

**What it means**: Connection failed.

**What ytrix does**:

- Batch copies keep the interrupted task for `--resume`. A create request may already have succeeded. Follow the [recovery steps](#batch-operation-failed-mid-way) before retrying.

**What you can do**:

- Check internet connection
- If using proxy, verify it's working

## Quota Costs

| Operation                  | Units |
| -------------------------- | ----- |
| List playlists             | 1     |
| List playlist items        | 1     |
| Get video details          | 1     |
| Create playlist            | 50    |
| Add video to playlist      | 50    |
| Remove video from playlist | 50    |
| Update playlist metadata   | 51    |

Daily limit: 10,000 units per project.

## Common Scenarios

### Batch operation failed mid-way

```bash
# Check journal status
ytrix journal_status

# Resume with same input file
ytrix plists2mlists playlists.txt --resume
```

Resume reads failed and in-progress tasks from the journal, including sources that failed on the first read. If a source fails again, the journal records the latest error. Resume finishes any interrupted matching before copying. The journal clears automatically only after every playlist completes or is skipped.

If creation was interrupted before the target ID was saved, resume lists exact title matches on the signed-in channel and stops that task. **No match does not prove that creation failed.** Check the original account for renamed or private playlists. A matching title alone cannot identify a copy.

- To create a new copy, first check every uncertain task and resolve any stray copies. Run `ytrix plists2mlists playlists.txt --resume --retry-uncertain`. This authorizes a new creation for each uncertain task, even if a matching title is visible. It also replaces each saved target that returns 404 with a new full copy. Check that you are signed in to the right account first.
- To keep a copy and drop that source, account for all unfinished work before starting a fresh batch. A fresh batch replaces an unfinished journal as soon as at least one source loads. If all sources fail, the command reports the error and preserves the unfinished journal. If the sole source is resolved and no work remains, run `ytrix journal_status --clear`. An empty input file cannot start a batch or clear the journal.

A quota accounting warning means the local usage total may be low. A journal write error stops the batch. Correct the disk problem before resuming. If the journal is corrupt, both fresh and resumed copies refuse to replace it. Inspect the reported path and restore a valid file, or use `journal_status --clear` only if you intend to discard recovery data.

### Quota exhausted during batch

```bash
# Check quota status
ytrix quota_status

# Wait until midnight PT, then resume
ytrix plists2mlists playlists.txt --resume
```

### Multiple projects for large batches

Configure multiple projects in the same quota group:

```toml
[[projects]]
name = "proj1"
client_id = "..."
client_secret = "..."
quota_group = "batch-work"
priority = 0

[[projects]]
name = "proj2"
client_id = "..."
client_secret = "..."
quota_group = "batch-work"
priority = 1
```

Without `--project`, ytrix rotates between them when quota is exhausted.

### Rate limits despite retries

If you see persistent rate limits:

1. Add more projects to your quota group
1. Use `--throttle 2000` for slower requests
1. Reduce concurrent operations
