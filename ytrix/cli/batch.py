"""YouTube batch commands."""
# this_file: ytrix/cli/batch.py

from collections import Counter
from pathlib import Path
from typing import Any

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
    update_task,
)
from ytrix.logging import logger
from ytrix.models import Playlist, playlist_url
from ytrix.projects import get_project_manager
from ytrix.quota import (
    QuotaEstimate,
    can_afford_operation,
    format_quota_warning,
)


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
        self, file_path: str, dry_run: bool = False, resume: bool = False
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

        Example:
            ytrix plists2mlists playlists.txt --dry-run
            ytrix plists2mlists playlists.txt
            ytrix plists2mlists playlists.txt --resume  # After quota resets
        """
        config = load_config()

        journal, source_playlists = self._prepare_batch(config, Path(file_path), resume, dry_run)
        pending_tasks = get_pending_tasks(journal)
        estimate = self._batch_quota(config, pending_tasks, source_playlists)

        if dry_run:
            summary = get_journal_summary(journal)
            if self._json:
                return self._output(
                    {
                        "dry_run": True,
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

        self._execute_batch(config, journal, pending_tasks, source_playlists)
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
                    "summary": summary,
                    "tasks": [t.to_dict() for t in journal.tasks],
                }
            )
        return None

    def _prepare_batch(
        self, config: Config, path: Path, resume: bool, dry_run: bool
    ) -> tuple[Journal, list[Playlist]]:
        journal = load_journal() if resume else None
        if journal:
            summary = get_journal_summary(journal)
            if self._should_print:
                console.print(f"[blue]Resuming batch: {journal.batch_id}[/blue]")
                console.print(
                    f"  Completed: {summary['completed']}, "
                    f"Pending: {summary['pending']}, "
                    f"Failed: {summary['failed']}"
                )
            # Resuming - reload source playlists for pending tasks
            source_playlists = []
            for task in get_pending_tasks(journal):
                try:
                    playlist = extractor.extract_playlist(task.source_playlist_id)
                    source_playlists.append(playlist)
                except Exception as e:
                    logger.warning("Failed to reload {}: {}", task.source_playlist_id, e)

            return journal, source_playlists

        if resume and self._should_print:
            console.print("[yellow]No journal found, starting fresh[/yellow]")

        lines = dict.fromkeys(read_playlist_lines(path))

        if self._should_print:
            console.print(f"[blue]Extracting {len(lines)} source playlists...[/blue]")

        sources: dict[str, Playlist] = {}
        for line in lines:
            try:
                playlist = extractor.extract_playlist(line)
                if playlist.id in sources:
                    continue
                sources[playlist.id] = playlist
                if self._should_print:
                    console.print(f"  {playlist.title}: {len(playlist.videos)} videos")
            except Exception as e:
                if self._should_print:
                    console.print(f"[yellow]Skipped {line}: {e}[/yellow]")

        source_playlists = list(sources.values())
        if not source_playlists:
            raise ValueError("No valid playlists found")

        journal = create_journal([(p.id, p.title) for p in source_playlists], preview=dry_run)
        if not self._json:
            console.print("[blue]Loading target channel playlists for deduplication...[/blue]")
        targets = load_target_playlists_with_videos(config.channel_id)
        matches = analyze_batch_deduplication(source_playlists, targets)
        for source in source_playlists:
            result = matches.get(source.id)
            if result and result.match_type in (MatchType.EXACT, MatchType.PARTIAL):
                update_task(
                    journal,
                    source.id,
                    status=TaskStatus.SKIPPED if result.match_type == MatchType.EXACT else None,
                    match_type=result.match_type.value,
                    match_playlist_id=result.target_playlist.id if result.target_playlist else None,
                )
        return journal, source_playlists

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
    ) -> None:
        self._batch_client = self._get_youtube_client(config)
        assert self._manager is not None
        source_by_id = {p.id: p for p in source_playlists}
        handler = BatchOperationHandler(max_consecutive_errors=3)

        for task in pending_tasks:
            source = source_by_id.get(task.source_playlist_id)
            if source is None:
                continue

            switches_left = len(config.get_project_names())
            while True:
                error = self._copy_batch_playlist(journal, source, task)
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
        self, journal: Journal, source: Playlist, task: Task
    ) -> Exception | None:
        """Return remote errors for rotation. Local checkpoint failures must abort immediately."""
        partial = task.match_type == "partial"
        target_id = task.match_playlist_id if partial else task.target_playlist_id
        existing: Counter[str] = Counter()
        task.error = task.error_category = None
        if target_id is None:
            if task.create_started or task.status == TaskStatus.IN_PROGRESS:
                task.create_started = True
                try:
                    owned = api.list_my_playlists(self._batch_client)
                except Exception as error:
                    return error
                urls = [playlist_url(p.id) for p in owned if p.title == task.source_title]
                if urls:
                    return ValueError(
                        f"Check {' '.join(urls)} before retrying. "
                        "If it is a stray copy, delete it and resume, or remove the source "
                        "from the input and start a fresh batch."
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
        else:
            try:
                videos = api.get_playlist_videos(self._batch_client, target_id)
            except Exception as error:
                return error
            existing.update(v.id for v in videos)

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
                    if classify_error(error).category not in (
                        api.ErrorCategory.NOT_FOUND,
                        api.ErrorCategory.PERMISSION_DENIED,
                        api.ErrorCategory.INVALID_REQUEST,
                    ):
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
