---
title: Config Reference
nav_order: 3
---

# config.toml Reference

All settings live in `~/.ytrix/config.toml`.

## Single-Project (Minimal)

```toml
channel_id = "UCxxxxxxxxxxxxxxxxxx"

[oauth]
client_id     = "your-client-id.apps.googleusercontent.com"
client_secret = "your-client-secret"
```

## config.toml Keys

| Key                     | Type   | Required             | Description                                |
| ----------------------- | ------ | -------------------- | ------------------------------------------ |
| `channel_id`            | string | Yes                  | Your YouTube channel ID (starts with `UC`) |
| `[oauth].client_id`     | string | Without projects     | OAuth 2.0 Desktop client ID                |
| `[oauth].client_secret` | string | Without projects     | OAuth 2.0 Desktop client secret            |
| `[[projects]]`          | array  | No                   | Named GCP projects for quota rotation      |

## Multi-Project Setup

YouTube API quota is 10,000 units/day per GCP project. For separate legitimate use cases, configure multiple projects:

```toml
channel_id = "UCxxxxxxxxxx"

[[projects]]
name          = "personal"
client_id     = "personal-client-id.apps.googleusercontent.com"
client_secret = "personal-secret"
quota_group   = "personal"
priority      = 0

[[projects]]
name          = "client-work"
client_id     = "client-client-id.apps.googleusercontent.com"
client_secret = "client-secret"
quota_group   = "client"
priority      = 0
```

### `[[projects]]` Keys

| Key             | Type   | Description                                 |
| --------------- | ------ | ------------------------------------------- |
| `name`          | string | Unique project name (used with `--project`) |
| `client_id`     | string | OAuth 2.0 client ID for this project        |
| `client_secret` | string | OAuth 2.0 client secret for this project    |
| `quota_group`   | string | Group name for context switching            |
| `priority`      | int    | Lower = preferred; 0 is highest             |

### Credential selection

1. `--project` selects a named project, even if `--quota-group` is also present.
2. `--quota-group` selects an available project in the group.
3. Without either flag, two or more named projects use the project manager. Otherwise `[oauth]` takes precedence. A lone named project is used when `[oauth]` is absent.

With one named backup and `[oauth]`, `projects_select backup` warns that unflagged calls still use `[oauth]`. Use `--project backup` to select the backup for a command. Legacy calls count towards session usage and leave the backup's quota untouched. A named project called `default` always uses `tokens/default.json` and may require a new sign-in.

`projects_add` validates the complete file before replacing it with owner-only permissions (`0600`). Use `[[projects]]` tables. If the file contains an inline `projects = [...]` array, the command leaves it unchanged. Remove an empty array or convert its entries to tables before adding a project.

### Context Switching

With `--project NAME`, a batch stops on quota or rate limits. Repeat `--project NAME` with `--resume` to continue on the same account.

Without `--project`, a batch can switch to another project in the same `quota_group` when:

- Daily quota is exhausted (HTTP 403 `quotaExceeded`)
- YouTube rate limits the current project (HTTP 429)

Both paths skip exhausted projects and those in their 60-second cooldown. Each task allows at most one switch per configured project in a run. If no switch is possible, the batch stops for later resume.

**Important**: Do NOT use multiple projects to bypass quota limits for one use case — this violates Google's ToS. Request higher quota via the [YouTube API quota extension form](https://support.google.com/youtube/contact/yt_api_form).

## Quota Costs

| Operation                | Units   |
| ------------------------ | ------- |
| Playlist create          | 50      |
| Playlist update          | 50      |
| Playlist delete          | 50      |
| Video add / remove       | 50 each |
| Playlist list (per page) | 1       |
| Video metadata list      | 1       |

A batch copy of 10 playlists × 100 videos ≈ 50,500 units (needs ~5 projects at 10k each).

## Token Storage

| Path                          | Contents                      |
| ----------------------------- | ----------------------------- |
| `~/.ytrix/token.json`         | Legacy `[oauth]` token        |
| `~/.ytrix/tokens/{name}.json` | Per-project OAuth tokens      |
| `~/.ytrix/quota_state.json`   | Daily quota usage per project |

On load, ytrix restricts token permissions to `0600`. It checks the configured client ID and any stored scopes before reusing or refreshing a token. A different ID or insufficient scopes require authorization. Older tokens without a scopes field remain usable. A cached file shown by `config` only indicates that the file exists.

## API proxies

Set `WEBSHARE_PROXY_USER`, `WEBSHARE_PROXY_PASS`, `WEBSHARE_DOMAIN_NAME` and `WEBSHARE_PROXY_PORT` to route legacy and named YouTube API clients through the proxy. If the transport cannot use the proxy or `no_proxy` excludes `youtube.googleapis.com`, client setup stops before making a direct request.
