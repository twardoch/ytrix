"""YouTube yaml sync commands."""
# this_file: ytrix/cli/yaml_sync.py

from typing import Any

from rich.progress import Progress

from ytrix import api, extractor, yaml_ops
from ytrix.cli.base import BaseCLI, console
from ytrix.config import load_config
from ytrix.logging import logger
from ytrix.models import Playlist, extract_playlist_id


def _apply_changes(client: Any, new_pl: Playlist, changes: dict[str, Any]) -> list[str]:
    """Apply edits in order so reordering sees the updated membership.

    Returns:
        IDs of videos that could not be added.
    """
    # Apply metadata changes
    if any(k in changes for k in ("title", "description", "privacy")):
        api.update_playlist(
            client,
            new_pl.id,
            title=new_pl.title if "title" in changes else None,
            description=new_pl.description if "description" in changes else None,
            privacy=new_pl.privacy if "privacy" in changes else None,
        )

    # Handle video removals
    if "videos_removed" in changes:
        items = api.get_playlist_items(client, new_pl.id)
        item_by_video = {item.video_id: item for item in items}
        for vid_id in changes["videos_removed"]:
            if vid_id in item_by_video:
                api.remove_video_from_playlist(client, item_by_video[vid_id].item_id)
                logger.debug("Removed video {}", vid_id)

    # Handle video additions
    failed = []
    if "videos_added" in changes:
        for vid_id in changes["videos_added"]:
            try:
                api.add_video_to_playlist(client, new_pl.id, vid_id)
                logger.debug("Added video {}", vid_id)
            except Exception as e:
                logger.warning("Failed to add video {}: {}", vid_id, e)
                failed.append(vid_id)

    # Handle reordering (after adds/removes)
    if "videos_reordered" in changes and new_pl.videos:
        new_order = [v.id for v in new_pl.videos]
        api.reorder_playlist_videos(client, new_pl.id, new_order)
        logger.debug("Reordered playlist videos")
    return failed


class YamlSyncCLI(BaseCLI):
    """Commands for yaml sync."""

    def mlists2yaml(
        self, output: str = "playlists.yaml", details: bool = False
    ) -> str | dict[str, Any] | None:
        """Export all your playlists to YAML.

        Args:
            output: Output file path
            details: Include video details in export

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
            # Use yt-dlp to avoid API quota, fall back to API for private playlists
            if self._json:
                for playlist in playlists:
                    try:
                        extracted = extractor.extract_playlist(playlist.id)
                        playlist.videos = extracted.videos
                    except Exception:
                        playlist.videos = api.get_playlist_videos(client, playlist.id)
            else:
                with Progress(console=console, disable=(self._json or self._quiet)) as progress:
                    task = progress.add_task("Fetching video details...", total=len(playlists))
                    for playlist in playlists:
                        try:
                            extracted = extractor.extract_playlist(playlist.id)
                            playlist.videos = extracted.videos
                        except Exception:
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
        config = load_config()
        client = self._get_youtube_client(config)

        new_playlists = yaml_ops.load_yaml(file_path)
        if not self._json:
            console.print(f"[blue]Processing {len(new_playlists)} playlists...[/blue]")

        results: list[dict[str, Any]] = []

        for new_pl in new_playlists:
            try:
                # Get current state
                current = api.get_playlist_with_videos(client, new_pl.id)
                changes = yaml_ops.diff_playlists(current, new_pl)

                result: dict[str, Any] = {
                    "playlist_id": new_pl.id,
                    "title": new_pl.title,
                    "changes": changes,
                    "applied": False,
                }

                if not changes:
                    if not self._json:
                        console.print(f"  {new_pl.title}: no changes")
                    results.append(result)
                    continue

                if not self._json:
                    console.print(f"  {new_pl.title}:")
                    for key, val in changes.items():
                        console.print(f"    {key}: {val}")

                if dry_run:
                    results.append(result)
                    continue

                failed = _apply_changes(client, new_pl, changes)
                result["applied"] = not failed
                if failed:
                    result["videos_failed"] = failed
                    if not self._json:
                        console.print(f"[yellow]Could not add: {', '.join(failed)}[/yellow]")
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

        # Get playlist metadata from API (need privacy status)
        response = client.playlists().list(part="snippet,status", id=playlist_id).execute()
        if not response["items"]:
            raise ValueError(f"Playlist not found: {playlist_id}")
        item = response["items"][0]

        # Try yt-dlp for videos (no API quota), fall back to API for private playlists
        try:
            extracted = extractor.extract_playlist(playlist_id)
            videos = extracted.videos
        except Exception:
            videos = api.get_playlist_videos(client, playlist_id)

        playlist = Playlist(
            id=playlist_id,
            title=item["snippet"]["title"],
            description=item["snippet"].get("description", ""),
            privacy=item["status"]["privacyStatus"],
            videos=videos,
        )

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
