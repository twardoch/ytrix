"""YAML serialization and diff operations."""
# this_file: ytrix/yaml_ops.py

from collections import Counter
from pathlib import Path
from typing import Any

import yaml

from ytrix.models import Playlist


def playlists_to_yaml(playlists: list[Playlist], include_videos: bool = True) -> str:
    """Serialize playlists to YAML string."""
    data = {"playlists": [p.to_dict(include_videos=include_videos) for p in playlists]}
    result: str = yaml.dump(data, default_flow_style=False, allow_unicode=True, sort_keys=False)
    return result


def yaml_to_playlists(yaml_content: str) -> list[Playlist]:
    """Deserialize YAML string to playlists."""
    data = yaml.safe_load(yaml_content)
    if not data or "playlists" not in data:
        raise ValueError("Invalid YAML: missing 'playlists' key")
    playlists = [Playlist.from_dict(p) for p in data["playlists"]]
    for playlist_id, count in Counter(p.id for p in playlists).items():
        if count > 1:
            raise ValueError(f"Duplicate playlist ID: {playlist_id}")
    return playlists


def save_yaml(path: Path | str, playlists: list[Playlist], include_videos: bool = True) -> None:
    """Save playlists to YAML file."""
    content = playlists_to_yaml(playlists, include_videos)
    Path(path).write_text(content, encoding="utf-8")


def load_yaml(path: Path | str) -> list[Playlist]:
    """Load playlists from YAML file."""
    content = Path(path).read_text(encoding="utf-8")
    return yaml_to_playlists(content)


def diff_playlists(old: Playlist, new: Playlist) -> dict[str, Any]:
    """Compare two playlist states and return changes."""
    changes: dict[str, Any] = {}

    for name in ("title", "description", "privacy"):
        if name in new.given_fields and getattr(old, name) != getattr(new, name):
            changes[name] = {"old": getattr(old, name), "new": getattr(new, name)}

    if "videos" not in new.given_fields:
        return changes

    old_ids = [v.id for v in old.videos]
    new_ids = [v.id for v in new.videos]
    needed = Counter(new_ids)
    kept, removed = [], []
    for vid in old_ids:
        if needed[vid]:
            kept.append(vid)
            needed[vid] -= 1
        else:
            removed.append(vid)

    # Inserts append. Match existing copies first to avoid unnecessary moves.
    available = Counter(kept)
    added = []
    for vid in new_ids:
        if available[vid]:
            available[vid] -= 1
        else:
            added.append(vid)

    if added:
        changes["videos_added"] = added
    if removed:
        changes["videos_removed"] = removed
    if kept + added != new_ids:
        changes["videos_reordered"] = True

    return changes
