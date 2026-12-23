"""YouTube yaml sync commands."""
# this_file: ytrix/cli/yaml_sync.py

from collections import Counter
from typing import Any

from rich.progress import Progress

from ytrix import api, yaml_ops
from ytrix.cli.base import BaseCLI, console
from ytrix.config import load_config
from ytrix.logging import logger
from ytrix.models import Playlist, extract_playlist_id

_VISIBILITY = ("private", "unlisted", "public")


def _add_occurrence(client: Any, playlist_id: str, video_id: str, expected: int) -> None:
    """Check a lost response once. A missing occurrence may still commit later."""
    try:
        api.add_video_to_playlist(client, playlist_id, video_id)
    except Exception as exc:
        if api.classify_error(exc).category not in (
            api.ErrorCategory.NETWORK_ERROR,
            api.ErrorCategory.SERVER_ERROR,
        ):
            raise
        items = api.get_playlist_items(client, playlist_id)
        if sum(item.video_id == video_id for item in items) < expected:
            raise


def _apply_changes(client: Any, new_pl: Playlist, changes: dict[str, Any]) -> list[str]:
    """Apply edits in order so reordering sees the updated membership.

    Returns:
        IDs of videos that could not be added.
    """
    metadata = {k: changes[k]["new"] for k in ("title", "description", "privacy") if k in changes}
    expose = "privacy" in changes and _VISIBILITY.index(new_pl.privacy) > _VISIBILITY.index(
        changes["privacy"]["old"]
    )
    if metadata and not expose:
        api.update_playlist(client, new_pl.id, **metadata)

    wanted = [v.id for v in new_pl.videos]
    additions = changes.get("videos_added", [])
    counts = Counter(wanted) - Counter(additions)
    failed: list[str] = []
    for vid_id in additions:
        if vid_id in failed:
            continue
        try:
            _add_occurrence(client, new_pl.id, vid_id, counts[vid_id] + 1)
            counts[vid_id] += 1
            logger.debug("Added video {}", vid_id)
        except Exception as e:
            logger.warning("Failed to add video {}: {}", vid_id, e)
            failed.append(vid_id)

    if failed:
        return failed

    if "videos_removed" in changes:
        items = api.get_playlist_items(client, new_pl.id)
        # A duplicate may already have disappeared since the diff.
        current = Counter(item.video_id for item in items)
        surplus = (current - counts) & Counter(changes["videos_removed"])
        for item in reversed(items):
            if surplus[item.video_id]:
                api.remove_video_from_playlist(client, item.item_id)
                surplus[item.video_id] -= 1

    if "videos_reordered" in changes:
        api.reorder_playlist_videos(client, new_pl.id, wanted)

    if expose:
        if "videos" in new_pl.given_fields:
            items = api.get_playlist_items(client, new_pl.id)
            if [item.video_id for item in items] != wanted:
                raise ValueError("Playlist membership differs from YAML. Privacy unchanged.")
        api.update_playlist(client, new_pl.id, **metadata)
    return []


class YamlSyncCLI(BaseCLI):
    """Commands for yaml sync."""

    def mlists2yaml(
        self, output: str = "playlists.yaml", details: bool = False
    ) -> str | dict[str, Any] | None:
        """Export all your playlists to YAML.

        Args:
            output: Output file path
            details: Read current membership via the API (1 unit per page of up to 50 items)

        Example:
            ytrix mlists2yaml
            ytrix mlists2yaml --output my_playlists.yaml --details
        """
        config = load_config()
        client = self._get_youtube_client(config)

        if not self._json:
            console.print("[blue]Fetching playlists...[/blue]")
        playlists = api.list_my_playlists(client, config.channel_id)
        if not self._json:
            console.print(f"Found {len(playlists)} playlists")

        if details:
            with Progress(console=console, disable=not self._should_print) as progress:
                task = progress.add_task("Fetching video details...", total=len(playlists))
                for playlist in playlists:
                    playlist.videos = api.get_playlist_videos(client, playlist.id)
                    progress.advance(task)

        # With --json-output, print JSON and skip file
        if self._json:
            return self._output(
                {
                    "playlists": [p.to_dict(include_videos=details) for p in playlists],
                    "count": len(playlists),
                }
            )

        yaml_ops.save_yaml(output, playlists, include_videos=details)
        console.print(f"[green]Saved to: {output}[/green]")
        return output

    def yaml2mlists(self, file_path: str, dry_run: bool = False) -> dict[str, Any] | None:
        """Apply YAML edits to your playlists.

        Args:
            file_path: YAML file with playlist data
            dry_run: Show changes without applying

        Example:
            ytrix yaml2mlists playlists.yaml --dry-run
            ytrix yaml2mlists playlists.yaml
        """
        new_playlists = yaml_ops.load_yaml(file_path)
        config = load_config()
        client = self._get_youtube_client(config)

        if not self._json:
            console.print(f"[blue]Processing {len(new_playlists)} playlists...[/blue]")

        results: list[dict[str, Any]] = []

        for new_pl in new_playlists:
            try:
                # Get current state
                current = api.get_playlist_with_videos(client, new_pl.id)
                changes = yaml_ops.diff_playlists(current, new_pl)
                title = new_pl.title if "title" in new_pl.given_fields else current.title

                result: dict[str, Any] = {
                    "playlist_id": new_pl.id,
                    "title": title,
                    "changes": changes,
                    "applied": False,
                }

                if not changes:
                    if not self._json:
                        console.print(f"  {title}: no changes")
                    results.append(result)
                    continue

                if not self._json:
                    console.print(f"  {title}:")
                    for key, val in changes.items():
                        console.print(f"    {key}: {val}")

                if dry_run:
                    if "videos_reordered" in changes:
                        result["video_order"] = [v.id for v in new_pl.videos]
                        if not self._json:
                            console.print(f"    video_order: {result['video_order']}")
                    results.append(result)
                    continue

                failed = _apply_changes(client, new_pl, changes)
                result["applied"] = not failed
                if failed:
                    result["videos_failed"] = failed
                    result["error"] = "Additions failed or are uncertain. Check YouTube and rerun."
                    if "videos_removed" in changes:
                        result["removals_skipped"] = changes["videos_removed"]
                        if not self._json:
                            console.print(
                                "[yellow]Skipped removals because additions failed[/yellow]"
                            )
                    if not self._json:
                        console.print(f"[yellow]Could not add: {', '.join(failed)}[/yellow]")
                        console.print(result["error"])
                results.append(result)

            except Exception as e:
                if not self._json:
                    console.print(f"[red]Error processing {new_pl.id}: {e}[/red]")
                results.append(
                    {
                        "playlist_id": new_pl.id,
                        "title": new_pl.title,
                        "error": str(e),
                    }
                )

        if self._json:
            return self._output(
                {
                    "dry_run": dry_run,
                    "playlists_processed": len(results),
                    "playlists": results,
                }
            )

        if dry_run:
            console.print("[yellow]Dry run - no changes applied[/yellow]")
        elif any("videos_failed" in r or "error" in r for r in results):
            console.print("[red]Some edits failed[/red]")
        else:
            console.print("[green]Done[/green]")
        return None

    def mlist2yaml(self, url_or_id: str, output: str | None = None) -> str | dict[str, Any] | None:
        """Export single playlist to YAML.

        Args:
            url_or_id: Playlist URL or ID (must be on your channel)
            output: Output file path

        Example:
            ytrix mlist2yaml PLxxx
            ytrix mlist2yaml PLxxx --output mylist.yaml
        """
        config = load_config()
        client = self._get_youtube_client(config)

        playlist_id = extract_playlist_id(url_or_id)

        playlist = api.get_playlist_with_videos(client, playlist_id)

        if self._json:
            return self._output({"playlist": playlist.to_dict(include_videos=True)})

        out_path = output or f"playlist_{playlist_id}.yaml"
        yaml_ops.save_yaml(out_path, [playlist])

        console.print(f"[green]Saved to: {out_path}[/green]")
        return out_path

    def yaml2mlist(self, file_path: str, dry_run: bool = False) -> dict[str, Any] | None:
        """Apply YAML edits to single playlist.

        Args:
            file_path: YAML file with playlist data
            dry_run: Show changes without applying

        Example:
            ytrix yaml2mlist mylist.yaml --dry-run
            ytrix --json-output yaml2mlist mylist.yaml
        """
        # Reuse yaml2mlists since it handles single playlists too
        return self.yaml2mlists(file_path, dry_run=dry_run)
