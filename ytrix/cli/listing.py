"""YouTube listing commands."""
# this_file: ytrix/cli/listing.py

from typing import Any

from ytrix import api, extractor
from ytrix.cli.base import BaseCLI, console
from ytrix.config import load_config
from ytrix.models import playlist_url


class ListingCLI(BaseCLI):
    """Commands for listing."""

    def ls(
        self, count: bool = False, user: str | None = None, urls: bool = False
    ) -> dict[str, Any] | None:
        """List playlists.

        Args:
            count: Show video count for each playlist (slower, requires extra API calls)
            user: Channel URL, @handle, or channel ID to list playlists from (uses yt-dlp)
            urls: Output only playlist URLs, one per line or as JSON playlist entries.

        Example:
            ytrix ls                          # List your playlists
            ytrix ls --count                  # Include video counts
            ytrix ls --user @fontlabtv        # List another channel's playlists
            ytrix ls --user @fontlabtv --urls # URLs only, pipe to file
            ytrix --json-output ls
        """
        # List another user's playlists via yt-dlp
        if user:
            if not self._json and not urls:
                console.print(f"[blue]Fetching playlists from {user}...[/blue]")

            playlists = extractor.extract_channel_playlists(user)

        else:
            config = load_config()
            client = self._get_youtube_client(config)
            if not self._json and not urls:
                console.print("[blue]Fetching playlists...[/blue]")
            playlists = api.list_my_playlists(client, config.channel_id)

        # URLs-only output for piping to plists2mlist
        if urls:
            if self._json:
                entries = [{"url": playlist_url(p.id, www=False)} for p in playlists]
                return self._output({"count": len(entries), "playlists": entries})
            for p in playlists:
                print(playlist_url(p.id, www=False))
            return None

        # Fetch video counts if requested (uses yt-dlp to avoid API quota)
        video_counts: dict[str, int] = {}
        if count and playlists:
            if not self._json:
                console.print("[blue]Fetching video counts...[/blue]")
            for p in playlists:
                try:
                    # Try yt-dlp first (no API quota)
                    video_counts[p.id] = extractor.get_video_count(p.id)
                except Exception:
                    if user:
                        raise
                    # Fall back to API for private playlists
                    videos = api.get_playlist_videos(client, p.id)
                    video_counts[p.id] = len(videos)

        if self._json:
            playlist_data = []
            for p in playlists:
                pl_entry: dict[str, Any] = {"id": p.id, "title": p.title, "privacy": p.privacy}
                if count:
                    pl_entry["video_count"] = video_counts.get(p.id, 0)
                playlist_data.append(pl_entry)
            return self._output({"count": len(playlists), "playlists": playlist_data})

        if not playlists:
            console.print("[yellow]No playlists found[/yellow]")
            return None

        console.print(f"Found {len(playlists)} playlists:\n")
        for p in playlists:
            privacy_tag = f" \\[{p.privacy}]" if not user and p.privacy != "public" else ""
            count_tag = f" ({video_counts[p.id]} videos)" if count else ""
            console.print(f"  {p.title}{privacy_tag}{count_tag}")
            console.print(f"    [dim]{playlist_url(p.id, www=False)}[/dim]")

        return None
