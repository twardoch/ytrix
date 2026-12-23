# ytrix TODO

Details in [PLAN.md](PLAN.md). Finished work is in [CHANGELOG.md](CHANGELOG.md).

## Batch reliability

- [ ] Remember the created playlist in the journal before adding videos, so an interrupted copy is continued instead of duplicated
- [ ] Retry the interrupted playlist in the same run after a quota switch in `plists2mlists`
- [ ] Record API usage per project, so `projects` shows real numbers

## Quota use

- [ ] ETag support in `cache.py` and `api.py` for conditional playlist reads
- [ ] Record quota for list calls

## GCP setup

- [ ] `--guide-oauth` flag for `gcp_clone`

## Journal

- [ ] `--skip-failed` flag for `plists2mlists`
- [ ] Remove stale entries (`journal_cleanup`)

## Ideas

- [ ] Playlist description templates
- [ ] Watch later playlist support
- [ ] Playlist thumbnail management
