"""YouTube transcripts commands."""
# this_file: ytrix/cli/transcripts.py

from pathlib import Path
from typing import Any

from ytrix import info
from ytrix.cli.base import BaseCLI, console, read_playlist_lines


def _video_tasks(playlist: info.PlaylistInfo, folder: Path) -> list[info.VideoDownloadTask]:
    """Use the same numbering as the saved subtitles."""
    return [
        info.VideoDownloadTask(
            video_id=v.id, output_path=folder / info._video_filename(i, v.title), title=v.title
        )
        for i, v in enumerate(playlist.videos)
    ]


class TranscriptsCLI(BaseCLI):
    """Commands for transcripts."""

    def _download(
        self, video_tasks: list[info.VideoDownloadTask], video_lang: str, video_proxy: bool
    ) -> tuple[int, int]:
        def video_progress_cb(idx: int, total: int, title: str) -> None:
            if not self._json:
                console.print(f"  [{idx + 1}/{total}] {title[:50]}...")

        return info.download_videos_batch(
            video_tasks,
            lang=video_lang,
            use_proxy=video_proxy,
            progress_callback=video_progress_cb,
        )

    def plist2info(
        self,
        url_or_id: str,
        output: str | None = None,
        max_languages: int = 5,
        langs: str | tuple[str, ...] | list[str] | None = None,
        delay: float = 0.5,
        subtitle_delay: int = 1000,
        video: bool = False,
        video_lang: str = "en",
        video_proxy: bool = False,
    ) -> str | dict[str, Any] | None:
        """Extract playlist info with subtitles and transcripts.

        Downloads all available subtitles and converts them to markdown transcripts.
        Creates a folder structure:
          output_folder/Playlist_Title/
            001_Video_Title.en.srt
            001_Video_Title.en.md
            001_Video_Title.mp4  (if --video)
            playlist.yaml

        Args:
            url_or_id: Playlist URL or ID
            output: Output directory (default: current directory)
            max_languages: Max subtitle languages per video (default: 5)
            langs: Comma-separated ISO language codes (e.g., "en,ru").
                   Takes precedence over max_languages when provided.
            delay: Seconds between video processing (default: 0.5)
            subtitle_delay: Milliseconds between subtitle downloads (default: 1000,
                           increase to 2000-3000 if hitting 429 rate limit errors)
            video: Download videos (highest quality with preferred audio language)
            video_lang: Preferred audio language for video (default: "en").
                       Useful for YouTube auto-dubbed videos.
            video_proxy: Use rotating proxy for video downloads (default: False)

        Example:
            ytrix plist2info PLxxx
            ytrix plist2info PLxxx --output ./transcripts
            ytrix plist2info PLxxx --langs en,ru  # Only English and Russian
            ytrix plist2info PLxxx --max-languages 3 --delay 1.0
            ytrix plist2info PLxxx --subtitle-delay 2000  # Slower for rate limits
            ytrix plist2info PLxxx --video  # Also download videos
            ytrix plist2info PLxxx --video --video-lang de  # German audio preferred
        """
        output_dir = Path(output) if output else Path.cwd()

        # Configure subtitle throttle delay
        info.set_subtitle_throttle_delay(subtitle_delay)

        if not self._json:
            console.print("[blue]Extracting playlist info...[/blue]")

        def progress_cb(idx: int, total: int, title: str) -> None:
            if not self._json:
                console.print(f"  [{idx + 1}/{total}] {title[:60]}...")

        playlist = info.extract_and_save_playlist_info(
            url_or_id,
            output_dir,
            max_languages=max_languages,
            langs=langs,
            progress_callback=progress_cb,
            video_delay=delay,
        )

        playlist_folder = output_dir / info._sanitize_filename(playlist.title)

        # Deferred video download: process after all metadata/subtitles are done
        videos_downloaded = 0
        videos_failed = 0
        if video and playlist.videos:
            if not self._json:
                console.print(f"\n[blue]Downloading {len(playlist.videos)} videos...[/blue]")

            video_tasks = _video_tasks(playlist, playlist_folder)
            videos_downloaded, videos_failed = self._download(video_tasks, video_lang, video_proxy)

        if self._json:
            result = {
                "playlist_id": playlist.id,
                "title": playlist.title,
                "video_count": len(playlist.videos),
                "output_folder": str(playlist_folder),
            }
            if video:
                result["videos_downloaded"] = videos_downloaded
                result["videos_failed"] = videos_failed
            return self._output(result)

        console.print(f"[green]Saved to: {playlist_folder}[/green]")
        console.print(f"  {len(playlist.videos)} videos processed")
        if video:
            console.print(f"  {videos_downloaded} videos downloaded, {videos_failed} failed")
        return str(playlist_folder)

    def plists2info(
        self,
        file_path: str,
        output: str | None = None,
        max_languages: int = 5,
        langs: str | tuple[str, ...] | list[str] | None = None,
        delay: float = 0.5,
        subtitle_delay: int = 1000,
        parallel: bool | None = None,
        video: bool = False,
        video_lang: str = "en",
        video_proxy: bool = False,
    ) -> list[str] | dict[str, Any] | None:
        """Extract info from multiple playlists with subtitles and transcripts.

        Processes each playlist from the input file and creates a subfolder for each.
        Downloads all available subtitles and converts them to markdown transcripts.

        When rotating proxy is configured, playlists are processed in parallel for
        significant speedup (each parallel request uses a different IP).

        Video downloads are deferred until ALL playlists' metadata and subtitles
        have been processed, then downloaded sequentially at the end.

        Args:
            file_path: Text file with playlist URLs/IDs (one per line)
            output: Output directory (default: current directory)
            max_languages: Max subtitle languages per video (default: 5)
            langs: Comma-separated ISO language codes (e.g., "en,ru").
                   Takes precedence over max_languages when provided.
            delay: Seconds between video processing (default: 0.5, ignored with proxy)
            subtitle_delay: Milliseconds between subtitle downloads (default: 1000,
                           increase to 2000-3000 if hitting 429 rate limit errors)
            parallel: Use parallel processing (default: auto based on proxy status)
            video: Download videos (highest quality with preferred audio language)
            video_lang: Preferred audio language for video (default: "en").
                       Useful for YouTube auto-dubbed videos.
            video_proxy: Use rotating proxy for video downloads (default: False)

        Example:
            ytrix plists2info playlists.txt
            ytrix plists2info playlists.txt --output ./transcripts
            ytrix plists2info playlists.txt --langs en,ru  # Only English and Russian
            ytrix plists2info playlists.txt --max-languages 2 --delay 1.0
            ytrix plists2info playlists.txt --subtitle-delay 2000  # Slower for rate limits
            ytrix plists2info playlists.txt --video  # Also download all videos
            ytrix plists2info playlists.txt --video --video-lang de  # German audio
        """
        from concurrent.futures import ThreadPoolExecutor, as_completed

        output_dir = Path(output) if output else Path.cwd()

        # Configure subtitle throttle delay
        info.set_subtitle_throttle_delay(subtitle_delay)

        lines = read_playlist_lines(Path(file_path))

        use_parallel = parallel if parallel is not None else info.is_proxy_enabled()
        workers = info.MAX_PARALLEL_WORKERS if use_parallel else 1

        if not self._json:
            mode = f"parallel ({workers} workers)" if workers > 1 else "sequential"
            console.print(f"[blue]Processing {len(lines)} playlists ({mode})...[/blue]")

        results: list[dict[str, Any]] = []
        output_folders: list[str] = []
        # Collect video download tasks from all playlists for deferred download
        all_video_tasks: list[info.VideoDownloadTask] = []

        def process_playlist(url: str) -> tuple[dict[str, Any], list[info.VideoDownloadTask]]:
            """Process a single playlist and return result dict + video tasks."""
            video_tasks: list[info.VideoDownloadTask] = []
            try:
                playlist = info.extract_and_save_playlist_info(
                    url,
                    output_dir,
                    max_languages=max_languages,
                    langs=langs,
                    progress_callback=None,  # No per-video progress in parallel mode
                    video_delay=delay,
                )
                playlist_folder = output_dir / info._sanitize_filename(playlist.title)

                # Build video download tasks if video flag is set
                if video:
                    video_tasks = _video_tasks(playlist, playlist_folder)

                return (
                    {
                        "playlist_id": playlist.id,
                        "title": playlist.title,
                        "video_count": len(playlist.videos),
                        "output_folder": str(playlist_folder),
                        "success": True,
                    },
                    video_tasks,
                )
            except Exception as e:
                return ({"url": url, "error": str(e), "success": False}, video_tasks)

        if workers > 1 and len(lines) > 1:
            # Parallel playlist processing
            completed = 0
            with ThreadPoolExecutor(max_workers=workers) as executor:
                futures = {executor.submit(process_playlist, url): url for url in lines}
                for future in as_completed(futures):
                    url = futures[future]
                    result, video_tasks = future.result()
                    completed += 1
                    results.append(result)
                    all_video_tasks.extend(video_tasks)

                    if not self._json:
                        if result.get("success"):
                            title = result.get("title", url)[:50]
                            console.print(f"[{completed}/{len(lines)}] [green]✓[/green] {title}")
                            output_folders.append(result["output_folder"])
                        else:
                            err = result.get("error")
                            console.print(f"[{completed}/{len(lines)}] [red]✗[/red] {url}: {err}")
        else:
            # Sequential processing (original behavior)
            for i, line in enumerate(lines):
                if not self._json:
                    console.print(f"\n[bold][{i + 1}/{len(lines)}][/bold] {line}")

                result, video_tasks = process_playlist(line)
                results.append(result)
                all_video_tasks.extend(video_tasks)

                if result.get("success"):
                    output_folders.append(result["output_folder"])
                    if not self._json:
                        console.print(f"  [green]Saved: {result['output_folder']}[/green]")
                else:
                    if not self._json:
                        console.print(f"  [red]Error: {result.get('error')}[/red]")

        # Deferred video download: process ALL videos after ALL metadata/subtitles done
        videos_downloaded = 0
        videos_failed = 0
        if video and all_video_tasks:
            if not self._json:
                console.print(
                    f"\n[blue]Downloading {len(all_video_tasks)} videos "
                    f"(deferred from {len(output_folders)} playlists)...[/blue]"
                )

            videos_downloaded, videos_failed = self._download(
                all_video_tasks, video_lang, video_proxy
            )

        if self._json:
            result_dict: dict[str, Any] = {
                "playlists_processed": len(results),
                "playlists": results,
            }
            if video:
                result_dict["videos_downloaded"] = videos_downloaded
                result_dict["videos_failed"] = videos_failed
            return self._output(result_dict)

        success_count = len([r for r in results if r.get("success")])
        console.print(f"\n[green]Done! Processed {success_count}/{len(lines)} playlists.[/green]")
        if video:
            console.print(
                f"[green]Videos: {videos_downloaded} downloaded, {videos_failed} failed[/green]"
            )
        return output_folders
