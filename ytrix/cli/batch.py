"""YouTube batch commands."""
# this_file: ytrix/cli/batch.py

from collections import Counter
from pathlib import Path
from typing import Any

from googleapiclient.errors import HttpError
from rich.progress import Progress

from ytrix import api, extractor
from ytrix.api import BatchAction, BatchOperationHandler, classify_error, display_error
from ytrix.cli.base import BaseCLI, console, read_playlist_lines
from ytrix.config import Config, load_config
from ytrix.dedup import MatchType, analyze_batch_deduplication, load_target_playlists_with_videos
from ytrix.journal import (
    Journal,
    Task,
    TaskStatus,
    clear_journal,
    create_journal,
    get_journal_summary,
    get_pending_tasks,
    load_journal,
    save_journal,
    update_task,
)
from ytrix.logging import logger
from ytrix.models import InvalidPlaylistError, Playlist, extract_playlist_id, playlist_url
from ytrix.projects import get_project_manager
from ytrix.quota import (
    QuotaEstimate,
    can_afford_operation,
    format_quota_warning,
)


def _video_rejected(error: api.APIError) -> bool:
    """Only skip errors that identify the video, never a playlist or credentials."""
    if error.status_code == 400:
        return error.reason in (
            "invalidVideoId",
            "videoAlreadyInPlaylist",
            "videoAlreadyExists",
        ) or (
            error.reason in ("duplicate", "invalidValue", "invalid")
            and error.location in ("videoId", "resourceId.videoId", "snippet.resourceId.videoId")
        )
    return error.status_code == 404 and error.reason == "videoNotFound"


class BatchCLI(BaseCLI):
    """Commands for batch."""

    def journal_status(
        self, clear: bool = False, pending_only: bool = False
    ) -> dict[str, Any] | None:
        """Show batch operation journal status.

        Displays the current batch operation journal, including task counts by status
        and details of incomplete tasks. Use --clear to delete the journal.

        Args:
            clear: Delete the journal file
            pending_only: Show only pending and failed tasks (tasks that need work)

        Example:
            ytrix journal_status               # Show journal status
            ytrix journal_status --clear       # Clear the journal
            ytrix journal_status --pending-only # Show only incomplete tasks
            ytrix --json-output journal_status
        """
        if clear:
            clear_journal()
            msg = "Journal cleared"
            if self._json:
                return self._output({"cleared": True})
            console.print(f"[green]{msg}[/green]")
            return None

        journal = load_journal()
        if journal is None:
            if self._json:
                return self._output({"exists": False})
            console.print("[yellow]No journal found[/yellow]")
            return None

        summary = get_journal_summary(journal)

        # Filter tasks if pending_only
        if pending_only:
            filtered_tasks = [
                t
                for t in journal.tasks
                if t.status in (TaskStatus.PENDING, TaskStatus.FAILED, TaskStatus.IN_PROGRESS)
            ]
        else:
            filtered_tasks = journal.tasks

        if self._json:
            tasks_data = [t.to_dict() for t in filtered_tasks]
            return self._output(
                {
                    "batch_id": journal.batch_id,
                    "created_at": journal.created_at,
                    "summary": summary,
                    "tasks": tasks_data,
                    "pending_only": pending_only,
                }
            )

        console.print(f"[bold]Batch:[/bold] {journal.batch_id}")
        console.print(f"[bold]Created:[/bold] {journal.created_at}")
        console.print()
        console.print("[bold]Summary:[/bold]")
        console.print(f"  Total: {summary['total']}")
        console.print(f"  [green]Completed: {summary['completed']}[/green]")
        console.print(f"  [blue]Skipped: {summary['skipped']}[/blue]")
        console.print(f"  [yellow]Pending: {summary['pending']}[/yellow]")
        console.print(f"  [yellow]In progress: {summary['in_progress']}[/yellow]")
        console.print(f"  [red]Failed: {summary['failed']}[/red]")

        # Show failed tasks with errors
        failed = [t for t in filtered_tasks if t.status == TaskStatus.FAILED]
        if failed:
            console.print()
            console.print("[bold red]Failed tasks:[/bold red]")
            for t in failed:
                console.print(f"  {t.source_title}")
                console.print(f"    [dim]Error: {t.error}[/dim]")
                console.print(f"    [dim]Retries: {t.retry_count}[/dim]")

        # Show pending tasks if pending_only
        if pending_only:
            pending = [
                t
                for t in filtered_tasks
                if t.status in (TaskStatus.PENDING, TaskStatus.IN_PROGRESS)
            ]
            if pending:
                console.print()
                console.print("[bold yellow]Pending tasks:[/bold yellow]")
                for t in pending:
                    console.print(f"  {t.source_title}")

        return None

    def plists2mlists(
        self,
        file_path: str,
        dry_run: bool = False,
        resume: bool = False,
        *,
        retry_uncertain: bool = False,
    ) -> dict[str, Any] | None:
        """Batch copy playlists one-to-one with deduplication and journaling.

        Copies each source playlist to a separate playlist on your channel.
        Handles API quota limits gracefully - use --resume to continue after quota resets.

        Features:
            - Skips targets with every distinct source video ID, even with extra videos
            - Adds missing videos when at least 75% of distinct source IDs match
            - Journals progress for resume across sessions
            - Resumes incomplete copies after temporary errors

        Args:
            file_path: Text file with playlist URLs/IDs (one per line)
            dry_run: Preview operations without making changes
            resume: Continue from previous journal (for quota limit recovery)
            retry_uncertain: Create new copies for uncertain creations or missing targets
                after checking the original account

        Example:
            ytrix plists2mlists playlists.txt --dry-run
            ytrix plists2mlists playlists.txt
            ytrix plists2mlists playlists.txt --resume  # After quota resets
        """
        config = load_config()

        try:
            journal, source_playlists, input_errors = self._prepare_batch(
                config, Path(file_path), resume, dry_run
            )
        except InvalidPlaylistError as error:
            return self._fail(str(error))
        if not self._json:
            for message in input_errors:
                console.print(message, style="red", markup=False)
        available = {p.id for p in source_playlists}
        pending_tasks = [t for t in get_pending_tasks(journal) if t.source_playlist_id in available]
        estimate = self._batch_quota(config, pending_tasks, source_playlists)

        if dry_run:
            summary = get_journal_summary(journal)
            if self._json:
                return self._output(
                    {
                        "dry_run": True,
                        "input_errors": input_errors,
                        "batch_id": journal.batch_id,
                        "summary": summary,
                        "quota_estimate": estimate.breakdown(),
                        "tasks": [t.to_dict() for t in journal.tasks],
                    }
                )
            console.print("[yellow]Dry run - no changes made[/yellow]")
            console.print(f"  Would create: {summary['pending']} playlists")
            console.print(f"  Will skip: {summary['skipped']} (already exist)")
            return None

        if pending_tasks:
            self._execute_batch(config, journal, pending_tasks, source_playlists, retry_uncertain)
        summary = get_journal_summary(journal)
        skipped = [vid for task in journal.tasks for vid in task.skipped_video_ids]
        summary["videos_skipped"] = len(skipped)
        if skipped and not self._json:
            console.print(f"[yellow]Skipped {len(skipped)} videos: {', '.join(skipped)}[/yellow]")
        if not get_pending_tasks(journal):
            clear_journal()
            if not self._json:
                console.print("[green]Batch complete![/green]")
        else:
            if not self._json:
                console.print(
                    f"[yellow]Batch incomplete: {summary['pending']} pending, "
                    f"{summary['in_progress']} in progress, {summary['failed']} failed[/yellow]"
                )
                console.print("Use --resume to continue when the issue is resolved")

        if self._json:
            return self._output(
                {
                    "batch_id": journal.batch_id,
                    "input_errors": input_errors,
                    "summary": summary,
                    "tasks": [t.to_dict() for t in journal.tasks],
                }
            )
        return None

    def _prepare_batch(
        self, config: Config, path: Path, resume: bool, dry_run: bool
    ) -> tuple[Journal, list[Playlist], list[str]]:
        input_errors: list[str] = []
        journal = load_journal() if resume else None
        fresh = journal is None
        if journal:
            summary = get_journal_summary(journal)
            if self._should_print:
                console.print(f"[blue]Resuming batch: {journal.batch_id}[/blue]")
                console.print(
                    f"  Completed: {summary['completed']}, "
                    f"Pending: {summary['pending']}, "
                    f"Failed: {summary['failed']}"
                )
            journal.preview = dry_run
        else:
            if resume and self._should_print:
                console.print("[yellow]No journal found, starting fresh[/yellow]")
            ids: dict[str, str] = {}
            for line in read_playlist_lines(path):
                try:
                    pid = extract_playlist_id(line)
                    ids[pid] = pid
                except InvalidPlaylistError as error:
                    input_errors.append(f"{line}: {error}")
            if not ids:
                raise InvalidPlaylistError("\n".join(input_errors))
            journal = create_journal(list(ids.items()), preview=True)

        sources: list[Playlist] = []
        unmatched: list[Playlist] = []
        for task in get_pending_tasks(journal):
            pid = task.source_playlist_id
            try:
                source = extractor.extract_playlist(pid)
            except Exception as error:
                if not self._json:
                    console.print(f"Failed to extract {pid}: {error}", style="red", markup=False)
                task.error_category = None
                update_task(
                    journal, pid, status=TaskStatus.FAILED if fresh else None, error=str(error)
                )
                continue
            sources.append(source)
            if self._should_print:
                console.print(f"  {source.title}: {len(source.videos)} videos")
            if (
                task.match_type is None
                and not task.target_playlist_id
                and not task.create_started
                and task.status != TaskStatus.IN_PROGRESS
            ):
                task.source_title = source.title
                task.error = None
                unmatched.append(source)

        if fresh and not dry_run:
            previous = load_journal()
            if not sources and previous and get_pending_tasks(previous):
                raise ValueError("No sources extracted. The unfinished journal was preserved.")
            journal.preview = False
            save_journal(journal)

        if unmatched:
            if self._should_print:
                console.print("[blue]Loading target channel playlists for deduplication...[/blue]")
            targets = load_target_playlists_with_videos(config.channel_id)
            for pid, result in analyze_batch_deduplication(unmatched, targets).items():
                update_task(
                    journal,
                    pid,
                    status=TaskStatus.SKIPPED
                    if result.match_type == MatchType.EXACT
                    else TaskStatus.PENDING,
                    match_type=result.match_type.value,
                    match_playlist_id=result.target_playlist.id if result.target_playlist else None,
                )
        return journal, sources, input_errors

    def _batch_quota(
        self, config: Config, pending_tasks: list[Task], source_playlists: list[Playlist]
    ) -> QuotaEstimate:
        pending_ids = {t.source_playlist_id for t in pending_tasks}
        total_videos = sum(len(p.videos) for p in source_playlists if p.id in pending_ids)
        estimate = QuotaEstimate(
            playlist_creates=len([t for t in pending_tasks if t.match_type != "partial"]),
            video_adds=total_videos,
            playlist_updates=len([t for t in pending_tasks if t.match_type == "partial"]),
        )

        # Pre-flight quota check - show quota across ALL projects
        manager = get_project_manager(config)
        quota_info = manager.total_available_quota()

        if not self._json:
            console.print()
            console.print(format_quota_warning(estimate))

            # Show multi-project quota summary
            if config.is_multi_project:
                console.print(
                    f"\n[blue]Available quota across {quota_info['num_projects']} projects "
                    f"(group: {quota_info['quota_group']}):[/blue]"
                )
                for proj in quota_info.get("projects", []):
                    status = "[red]EXHAUSTED[/red]" if proj.get("exhausted") else ""
                    console.print(
                        f"  {proj['name']}: {proj['used']:,} used, "
                        f"{proj['remaining']:,} remaining {status}"
                    )
                console.print(
                    f"  [bold]Total: {quota_info['total_remaining']:,} / "
                    f"{quota_info['total_limit']:,} available[/bold]"
                )

                # Check if we can afford with ALL projects combined
                if estimate.total <= quota_info["total_remaining"]:
                    console.print(
                        f"\n[green]✓ Operation needs {estimate.total:,} units, "
                        f"{quota_info['total_remaining']:,} available across all projects[/green]"
                    )
                else:
                    shortage = estimate.total - quota_info["total_remaining"]
                    console.print(
                        f"\n[red]✗ Operation needs {estimate.total:,} units but only "
                        f"{quota_info['total_remaining']:,} available across all projects. "
                        f"Shortage: {shortage:,} units.[/red]"
                    )
            else:
                # Single project mode
                can_afford, quota_msg = can_afford_operation(estimate)
                if not can_afford:
                    console.print(f"[yellow]Warning: {quota_msg}[/yellow]")
            console.print()
        return estimate

    def _execute_batch(
        self,
        config: Config,
        journal: Journal,
        pending_tasks: list[Task],
        source_playlists: list[Playlist],
        retry_uncertain: bool,
    ) -> None:
        self._batch_client = self._get_youtube_client(config)
        assert self._manager is not None
        source_by_id = {p.id: p for p in source_playlists}
        handler = BatchOperationHandler(max_consecutive_errors=3)

        for task in pending_tasks:
            source = source_by_id[task.source_playlist_id]

            switches_left = 0 if self._project is not None else len(config.get_project_names())
            while True:
                error = self._copy_batch_playlist(journal, source, task, retry_uncertain)
                if error is None:
                    update_task(journal, source.id, status=TaskStatus.COMPLETED)
                    handler.on_success()
                    self._manager.on_success()
                    if not self._json:
                        assert task.target_playlist_id is not None
                        url = playlist_url(task.target_playlist_id, www=False)
                        message = (
                            f"Updated: {url} (+{task.videos_added} videos)"
                            if task.match_type == "partial"
                            else f"Created: {url}"
                        )
                        console.print(f"[green]{message}[/green]")
                    break

                category = classify_error(error).category
                if switches_left and self._rotate_batch_project(config, category):
                    switches_left -= 1
                    update_task(journal, source.id, status=TaskStatus.PENDING)
                    continue

                action = handler.handle_error(source.id, error)
                update_task(
                    journal,
                    source.id,
                    status=TaskStatus.FAILED,
                    error=str(error),
                    error_category=category.name,
                    increment_retry=True,
                )
                if not self._json:
                    assert handler.last_error is not None
                    if handler.last_error.retryable:
                        handler.last_error.retryable = False
                        handler.last_error.user_action = "Use --resume to retry this task later."
                    display_error(handler.last_error)
                if action == BatchAction.STOP_ALL or category == api.ErrorCategory.RATE_LIMITED:
                    return
                break

    def _rotate_batch_project(self, config: Config, category: api.ErrorCategory) -> bool:
        manager = self._manager
        assert manager is not None
        if not config.is_multi_project:
            return False
        if category == api.ErrorCategory.QUOTA_EXCEEDED and manager.handle_quota_exhausted():
            reason = "quota"
        elif category == api.ErrorCategory.RATE_LIMITED and manager.handle_rate_limited():
            reason = "rate limit"
        else:
            return False

        self._batch_client = manager.get_client()
        if not self._json:
            console.print(
                f"[yellow]Switched to project '{manager.current_project.name}' "
                f"({reason} rotation)[/yellow]"
            )
        return True

    def _copy_batch_playlist(
        self, journal: Journal, source: Playlist, task: Task, retry_uncertain: bool
    ) -> Exception | None:
        """Return remote errors for rotation. Local checkpoint failures must abort immediately."""
        partial = task.match_type == "partial"
        target_id = task.match_playlist_id if partial else task.target_playlist_id
        existing: Counter[str] = Counter()
        task.error = task.error_category = None
        if target_id is not None:
            try:
                videos = api.get_playlist_videos(self._batch_client, target_id)
            except HttpError as http_error:
                failure: Exception = http_error
                if http_error.status_code != 404:
                    return failure
                if retry_uncertain is not True:
                    http_error.reason = (
                        f"Target playlist {target_id} not found. Check the original account, "
                        "then use --resume --retry-uncertain to create a new copy."
                    )
                    return failure
                target_id = task.target_playlist_id = task.match_playlist_id = None
                task.match_type = "none"
                partial = False
                task.videos_added = 0
                task.skipped_video_ids.clear()
            except Exception as error:
                return error
            else:
                existing.update(v.id for v in videos)

        if target_id is None:
            if retry_uncertain is not True and (
                task.create_started or task.status == TaskStatus.IN_PROGRESS
            ):
                task.create_started = True
                try:
                    owned = api.list_my_playlists(self._batch_client)
                except Exception as error:
                    return error
                urls = [playlist_url(p.id) for p in owned if p.title == task.source_title]
                matches = " ".join(urls) or "No matching title visible."
                return ValueError(
                    f"Creation uncertain for {task.source_title}. {matches} "
                    "Check the original account, including renamed playlists. "
                    "Only after confirming no unwanted copy remains, use "
                    "--resume --retry-uncertain to create a new copy."
                )

            task.source_title = source.title
            task.create_started = True
            update_task(journal, source.id, status=TaskStatus.IN_PROGRESS)
            try:
                target_id = api.create_playlist_raw(
                    self._batch_client, source.title, source.description
                )
            except Exception as error:
                status = classify_error(error).status_code
                task.create_started = status is None or status >= 500
                return error
            task.create_started = False

        update_task(journal, source.id, status=TaskStatus.IN_PROGRESS, target_playlist_id=target_id)
        skipped = set(task.skipped_video_ids)
        with Progress(console=console, disable=partial or not self._should_print) as progress:
            bar = progress.add_task("Adding videos...", total=len(source.videos))
            for video in source.videos:
                progress.advance(bar)
                if video.id in skipped:
                    continue
                if existing[video.id]:
                    if not partial:
                        existing[video.id] -= 1
                    continue
                try:
                    api.add_video_to_playlist_raw(self._batch_client, target_id, video.id)
                except Exception as error:
                    if not _video_rejected(classify_error(error)):
                        return error
                    logger.warning("Skipped video {}: {}", video.id, error)
                    skipped.add(video.id)
                    task.skipped_video_ids.append(video.id)
                    update_task(journal, source.id)
                    continue
                task.videos_added += 1
                if partial:
                    existing[video.id] += 1
        return None
