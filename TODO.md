# ytrix TODO

Details in [PLAN.md](PLAN.md). Finished work is in [CHANGELOG.md](CHANGELOG.md).

## Batch reliability

- [ ] Warn before a new `plists2mlists` batch replaces an unfinished journal
- [ ] Mark a project exhausted when a `--project` batch hits its quota
- [ ] Print JSON for input errors from `plists2mlists` and `yaml2mlists` under `--json-output`

## Release

- [ ] Let `publish.sh` continue to PyPI when the GitHub release already exists
- [ ] Choose one licence: metadata and README say MIT, `LICENSE` is Apache 2.0

## Quota use

- [ ] ETag support in `cache.py` and `api.py` for conditional playlist reads

## GCP setup

- [ ] `--guide-oauth` flag for `gcp_clone`

## Journal

- [ ] `--skip-failed` flag for `plists2mlists`
- [ ] Remove stale entries (`journal_cleanup`)

## Ideas

- [ ] Playlist description templates
- [ ] Watch later playlist support
- [ ] Playlist thumbnail management
