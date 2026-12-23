"""YouTube copying commands."""
# this_file: ytrix/cli/copying.py

from collections import defaultdict
from pathlib import Path
from typing import Any

from rich.progress import Progress

from ytrix import api, extractor
from ytrix.cli.base import BaseCLI, console, read_playlist_lines
from ytrix.config import load_config
from ytrix.dedup import (
    MatchResult,
    MatchType,
    find_matching_playlist,
    load_target_playlists_with_videos,
)
from ytrix.logging import logger
from ytrix.models import Playlist, Video, playlist_url
from ytrix.quota import (
    can_afford_operation,
    estimate_copy_cost,
)


def _validate_privacy(privacy: str) -> None:
    if privacy not in ("public", "unlisted", "private"):
        raise ValueError("--privacy must be 'public', 'unlisted', or 'private'")


class CopyingCLI(BaseCLI):
    """Commands for copying."""

    def _add_videos(
        self, client: Any, playlist_id: str, videos: list[Video], *, show_progress: bool = True
    ) -> tuple[int, list[dict[str, str]]]:
        """Continue after individual failures and retain skipped IDs for JSON."""
        skipped = []
        with Progress(
            console=console, disable=not show_progress or not self._should_print
        ) as progress:
            task = progress.add_task("Adding videos...", total=len(videos))
            for video in videos:
                try:
                    api.add_video_to_playlist(client, playlist_id, video.id)
                except Exception as e:
                    skipped.append({"id": video.id, "error": str(e)})
                    if not self._json:
                        console.print(f"[yellow]Skipped {video.id}: {e}[/yellow]")
                progress.advance(task)
        return len(videos) - len(skipped), skipped

    def plist2mlist(
        self,
        url_or_id: str,
        dry_run: bool = False,
        dedup: bool = True,
        title: str | None = None,
        privacy: str = "public",
    ) -> str | dict[str, Any] | None:
        """Copy external playlist to your channel.

        Args:
            url_or_id: Playlist URL or ID to copy
            dry_run: Show what would be created without making changes
            dedup: Check for existing duplicates before creating (default: True)
            title: Custom title for the new playlist (default: use source title)
            privacy: Privacy setting: public, unlisted, or private (default: public)

        Example:
            ytrix plist2mlist "https://youtube.com/playlist?list=PLxxx"
            ytrix plist2mlist PLxxx --dry-run
            ytrix plist2mlist PLxxx --no-dedup
            ytrix plist2mlist PLxxx --title "My Copy"
            ytrix plist2mlist PLxxx --privacy unlisted
        """
        _validate_privacy(privacy)

        logger.debug("plist2mlist called with url_or_id={}, dedup={}", url_or_id, dedup)

        if not self._json:
            console.print("[blue]Extracting playlist...[/blue]")
        source = extractor.extract_playlist(url_or_id)
        logger.debug("Extracted playlist: {} with {} videos", source.title, len(source.videos))

        if not self._json:
            console.print(f"Found: {source.title} ({len(source.videos)} videos)")

        # A dry run needs neither credentials nor deduplication, so it works before setup
        if dry_run:
            return self._preview_copy(source, title or source.title, privacy)

        config = load_config()
        match_result = MatchResult(MatchType.NONE)
        if dedup:
            if not self._json:
                console.print("[blue]Checking for duplicates...[/blue]")
            targets = load_target_playlists_with_videos(config.channel_id)
            if targets:
                match_result = find_matching_playlist(source, targets)

        target = match_result.target_playlist
        if match_result.match_type == MatchType.EXACT:
            assert target is not None
            return self._skip_existing(target)

        updating = match_result.match_type == MatchType.PARTIAL
        missing = match_result.missing_videos or []
        if updating and not self._json:
            assert target is not None
            pct = match_result.overlap_percent * 100
            console.print(f"[yellow]Partial match ({pct:.0f}%): {target.title}[/yellow]")
            console.print(f"[yellow]Adding {len(missing)} missing videos...[/yellow]")

        estimate = estimate_copy_cost(
            len(missing) if updating else len(source.videos), create_playlist=not updating
        )
        can_afford, quota_msg = can_afford_operation(estimate)
        if not can_afford:
            if not self._json:
                console.print(f"[red]{quota_msg}[/red]")
            raise ValueError(quota_msg)

        client = self._get_youtube_client(config)

        # Handle partial match - add missing videos to existing playlist
        if updating:
            assert target is not None  # guaranteed by PARTIAL match
            missing_ids = set(missing)
            videos_to_add = [v for v in source.videos if v.id in missing_ids]

            added, skipped = self._add_videos(client, target.id, videos_to_add)

            url = playlist_url(target.id)
            if not self._json:
                console.print(f"[green]Updated: {url}[/green]")
                return url

            return self._output(
                {
                    "action": "updated",
                    "playlist_id": target.id,
                    "url": url,
                    "title": target.title,
                    "videos_added": added,
                    "videos_skipped": skipped,
                }
            )

        # No match - create new playlist
        playlist_title = title or source.title
        if not self._json:
            console.print("[blue]Creating playlist on your channel...[/blue]")

        new_id = api.create_playlist(client, playlist_title, source.description, privacy)
        logger.debug("Created playlist with id={}", new_id)

        added, skipped = self._add_videos(client, new_id, source.videos)

        url = playlist_url(new_id)
        if not self._json:
            console.print(f"[green]Created: {url}[/green]")
            return url

        return self._output(
            {
                "playlist_id": new_id,
                "url": url,
                "title": playlist_title,
                "privacy": privacy,
                "videos_added": added,
                "videos_skipped": skipped,
            }
        )

    def _preview_copy(
        self, source: Playlist, playlist_title: str, privacy: str
    ) -> dict[str, Any] | None:
        result: dict[str, Any] = {
            "dry_run": True,
            "title": playlist_title,
            "privacy": privacy,
            "description": source.description,
            "video_count": len(source.videos),
            "videos": [{"id": v.id, "title": v.title} for v in source.videos],
            "quota_estimate": estimate_copy_cost(len(source.videos)).breakdown(),
        }
        if self._json:
            return self._output(result)
        console.print("[yellow]Dry run - would create:[/yellow]")
        console.print(f"  Title: {playlist_title}")
        console.print(f"  Privacy: {privacy}")
        console.print(f"  Videos: {len(source.videos)}")
        for v in source.videos[:5]:
            console.print(f"    - {v.title[:50]}")
        if len(source.videos) > 5:
            console.print(f"    ... and {len(source.videos) - 5} more")
        return None

    def _skip_existing(self, target: Playlist) -> str | dict[str, Any] | None:
        url = playlist_url(target.id)
        if not self._json:
            console.print(f"[green]Exact match found: {target.title}[/green]")
            console.print(f"[green]Skipping - existing playlist: {url}[/green]")
            return url
        return self._output(
            {
                "action": "skipped",
                "reason": "exact_match",
                "existing_playlist_id": target.id,
                "existing_playlist_title": target.title,
                "url": url,
            }
        )

    def plists2mlist(
        self,
        file_path: str,
        title: str | None = None,
        dry_run: bool = False,
        privacy: str = "public",
    ) -> str | dict[str, Any] | None:
        """Merge multiple playlists into one on your channel.

        Args:
            file_path: Text file with playlist URLs/IDs (one per line)
            title: Optional title for the merged playlist
            dry_run: Show what would be created without making changes
            privacy: Privacy setting: public, unlisted, or private (default: public)

        Example:
            ytrix plists2mlist playlists.txt
            ytrix plists2mlist playlists.txt --title "My Collection"
            ytrix plists2mlist playlists.txt --privacy unlisted
        """
        _validate_privacy(privacy)
        lines = read_playlist_lines(Path(file_path))

        if not self._json:
            console.print(f"[blue]Processing {len(lines)} playlists...[/blue]")

        all_videos = []
        source_playlists = []
        for line in lines:
            try:
                playlist = extractor.extract_playlist(line)
                if not self._json:
                    console.print(f"  {playlist.title}: {len(playlist.videos)} videos")
                source_playlists.append(
                    {"title": playlist.title, "video_count": len(playlist.videos)}
                )
                all_videos.extend(playlist.videos)
            except Exception as e:
                if not self._json:
                    console.print(f"[yellow]Skipped {line}: {e}[/yellow]")

        if not all_videos:
            raise ValueError("No videos found in any playlist")

        # Detect duplicates
        seen_ids: set[str] = set()
        duplicates: list[str] = []
        unique_videos = []
        for video in all_videos:
            if video.id in seen_ids:
                duplicates.append(video.id)
            else:
                seen_ids.add(video.id)
                unique_videos.append(video)

        if duplicates and not self._json:
            console.print(f"[yellow]Found {len(duplicates)} duplicate videos (skipped)[/yellow]")

        playlist_title = title or f"Merged Playlist ({len(unique_videos)} videos)"

        if dry_run:
            if self._json:
                return self._output(
                    {
                        "dry_run": True,
                        "title": playlist_title,
                        "privacy": privacy,
                        "source_playlists": source_playlists,
                        "unique_videos": len(unique_videos),
                        "duplicates_skipped": len(duplicates),
                    }
                )
            console.print("[yellow]Dry run - would create:[/yellow]")
            console.print(f"  Title: {playlist_title}")
            console.print(f"  Privacy: {privacy}")
            console.print(f"  Unique videos: {len(unique_videos)}")
            if duplicates:
                console.print(f"  Duplicates skipped: {len(duplicates)}")
            console.print(f"  From {len(source_playlists)} playlists")
            return None

        config = load_config()
        client = self._get_youtube_client(config)

        if not self._json:
            console.print(f"[blue]Creating merged playlist: {playlist_title}[/blue]")
        new_id = api.create_playlist(client, playlist_title, privacy=privacy)

        added, _ = self._add_videos(client, new_id, unique_videos)

        url = playlist_url(new_id)
        if not self._json:
            console.print(f"[green]Created: {url}[/green]")
            return url

        return self._output(
            {
                "playlist_id": new_id,
                "url": url,
                "title": playlist_title,
                "privacy": privacy,
                "videos_added": added,
                "duplicates_skipped": len(duplicates),
            }
        )

    def plist2mlists(
        self, url_or_id: str, by: str = "channel", dry_run: bool = False
    ) -> list[str] | dict[str, Any] | None:
        """Split playlist into sub-playlists by criterion.

        Args:
            url_or_id: Playlist URL or ID to split
            by: Criterion to split by ('channel' or 'year')
            dry_run: Show what would be created without making changes

        Example:
            ytrix plist2mlists PLxxx --by=channel
            ytrix plist2mlists PLxxx --by=year --dry-run
        """
        if by not in ("channel", "year"):
            raise ValueError("--by must be 'channel' or 'year'")

        if not self._json:
            console.print("[blue]Extracting playlist...[/blue]")
        source = extractor.extract_playlist(url_or_id)
        if not self._json:
            console.print(f"Found: {source.title} ({len(source.videos)} videos)")

        # Group videos by criterion
        groups: dict[str, list[Video]] = defaultdict(list)
        for video in source.videos:
            if by == "channel":
                key = video.channel or "Unknown Channel"
            else:  # year
                key = video.upload_date[:4] if video.upload_date else "Unknown Year"
            groups[key].append(video)

        # Preview mode
        if dry_run:
            planned = [
                {"title": f"{source.title} - {name}", "group": name, "video_count": len(vids)}
                for name, vids in groups.items()
            ]
            if self._json:
                return self._output(
                    {
                        "dry_run": True,
                        "source_title": source.title,
                        "split_by": by,
                        "playlists_planned": len(planned),
                        "playlists": planned,
                    }
                )
            console.print("[yellow]Dry run - would create:[/yellow]")
            for p in planned:
                console.print(f"  {p['title']}: {p['video_count']} videos")
            return None

        config = load_config()
        client = self._get_youtube_client(config)

        if not self._json:
            console.print(f"[blue]Creating {len(groups)} playlists...[/blue]")

        created_playlists: list[dict[str, Any]] = []

        for group_name, videos in groups.items():
            title = f"{source.title} - {group_name}"
            if not self._json:
                console.print(f"  {title}: {len(videos)} videos")

            new_id = api.create_playlist(client, title, source.description)

            added, _ = self._add_videos(client, new_id, videos, show_progress=False)

            url = playlist_url(new_id)
            created_playlists.append(
                {
                    "playlist_id": new_id,
                    "url": url,
                    "title": title,
                    "group": group_name,
                    "videos_added": added,
                }
            )
            if not self._json:
                console.print(f"[green]Created: {url}[/green]")

        if self._json:
            return self._output(
                {
                    "source_title": source.title,
                    "split_by": by,
                    "playlists_created": len(created_playlists),
                    "playlists": created_playlists,
                }
            )

        return [p["url"] for p in created_playlists]
