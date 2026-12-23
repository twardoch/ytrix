"""Journal for tracking batch operations across sessions.

Keeps a record of what we're doing, so if a run fails or hits a quota limit,
we can pick up exactly where we left off without redoing work.
"""
# this_file: ytrix/journal.py

import json
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from ytrix.config import get_config_dir, write_json_atomic
from ytrix.logging import logger


class TaskStatus(StrEnum):
    """The current state of a batch task.

    Tracks whether a sync operation is waiting, running, done, or broken.
    """

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"  # Skipped due to deduplication


@dataclass
class Task:
    """A single sync operation tracking one source playlist to one target.

    Records exactly what happened: how many videos were added, what broke if
    it failed, and what to try next.
    """

    source_playlist_id: str
    source_title: str
    target_playlist_id: str | None = None
    status: TaskStatus = TaskStatus.PENDING
    error: str | None = None
    error_category: str | None = None  # ErrorCategory name from api.py
    retry_count: int = 0
    videos_added: int = 0
    last_updated: str = ""
    match_type: str | None = None  # "exact", "partial", "none"
    match_playlist_id: str | None = None  # ID of matching target playlist
    create_started: bool = False
    skipped_video_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Convert the task into a dictionary for JSON storage."""
        return {
            "source_playlist_id": self.source_playlist_id,
            "source_title": self.source_title,
            "target_playlist_id": self.target_playlist_id,
            "status": self.status.value,
            "error": self.error,
            "error_category": self.error_category,
            "retry_count": self.retry_count,
            "videos_added": self.videos_added,
            "last_updated": self.last_updated,
            "match_type": self.match_type,
            "match_playlist_id": self.match_playlist_id,
            "create_started": self.create_started,
            "skipped_video_ids": self.skipped_video_ids,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Task":
        """Rebuild a Task object from a JSON dictionary."""
        return cls(
            source_playlist_id=data["source_playlist_id"],
            source_title=data["source_title"],
            target_playlist_id=data.get("target_playlist_id"),
            status=TaskStatus(data.get("status", "pending")),
            error=data.get("error"),
            error_category=data.get("error_category"),
            retry_count=data.get("retry_count", 0),
            videos_added=data.get("videos_added", 0),
            last_updated=data.get("last_updated", ""),
            match_type=data.get("match_type"),
            match_playlist_id=data.get("match_playlist_id"),
            create_started=data.get("create_started", False),
            skipped_video_ids=data.get("skipped_video_ids", []),
        )


@dataclass
class Journal:
    """Batch operation journal with persistence."""

    batch_id: str
    created_at: str
    tasks: list[Task] = field(default_factory=list)
    preview: bool = False  # Previews stay in memory, so they never replace a resumable journal

    def to_dict(self) -> dict[str, Any]:
        """Convert the task into a dictionary for JSON storage."""
        return {
            "batch_id": self.batch_id,
            "created_at": self.created_at,
            "tasks": [t.to_dict() for t in self.tasks],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Journal":
        """Rebuild a Task object from a JSON dictionary."""
        if not isinstance(data["tasks"], list):
            raise ValueError("tasks must be a list")
        tasks: dict[str, Task] = {}
        for entry in data["tasks"]:
            task = Task.from_dict(entry)
            tasks.setdefault(task.source_playlist_id, task)
        return cls(
            batch_id=data["batch_id"],
            created_at=data["created_at"],
            tasks=list(tasks.values()),
        )


def get_journal_path() -> Path:
    """Get path to journal file."""
    return get_config_dir() / "journal.json"


def load_journal() -> Journal | None:
    """Load journal from disk, returns None if not found."""
    path = get_journal_path()
    try:
        with open(path) as f:
            data = json.load(f)
        journal = Journal.from_dict(data)
        logger.debug("Loaded journal with {} tasks", len(journal.tasks))
        return journal
    except FileNotFoundError:
        return None
    except (ValueError, KeyError, TypeError) as e:
        raise ValueError(f"Corrupt journal at {path}: {e}") from e


def save_journal(journal: Journal) -> None:
    """Save journal to disk, unless it is only a preview."""
    if journal.preview:
        return
    path = get_journal_path()
    write_json_atomic(path, journal.to_dict())
    logger.debug("Saved journal to {}", path)


def clear_journal() -> None:
    """Delete journal file."""
    path = get_journal_path()
    if path.exists():
        path.unlink()
        logger.debug("Cleared journal")


def create_journal(source_playlists: list[tuple[str, str]], preview: bool = False) -> Journal:
    """Create a new journal for batch operations.

    Args:
        source_playlists: List of (playlist_id, title) tuples
        preview: Keep the journal in memory only
    """
    if not preview:
        load_journal()  # Refuse to overwrite unreadable recovery data.
    now = datetime.now().isoformat()
    batch_id = f"batch_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    tasks = [
        Task(
            source_playlist_id=pid,
            source_title=title,
            last_updated=now,
        )
        for pid, title in source_playlists
    ]
    journal = Journal(batch_id=batch_id, created_at=now, tasks=tasks, preview=preview)
    save_journal(journal)
    return journal


def update_task(
    journal: Journal,
    source_playlist_id: str,
    status: TaskStatus | None = None,
    target_playlist_id: str | None = None,
    error: str | None = None,
    error_category: str | None = None,
    videos_added: int | None = None,
    match_type: str | None = None,
    match_playlist_id: str | None = None,
    increment_retry: bool = False,
) -> None:
    """Update a task in the journal and save."""
    for task in journal.tasks:
        if task.source_playlist_id == source_playlist_id:
            if status is not None:
                task.status = status
            if target_playlist_id is not None:
                task.target_playlist_id = target_playlist_id
            if error is not None:
                task.error = error
            if error_category is not None:
                task.error_category = error_category
            if videos_added is not None:
                task.videos_added = videos_added
            if match_type is not None:
                task.match_type = match_type
            if match_playlist_id is not None:
                task.match_playlist_id = match_playlist_id
            if increment_retry:
                task.retry_count += 1
            task.last_updated = datetime.now().isoformat()
            break
    save_journal(journal)


def get_pending_tasks(journal: Journal) -> list[Task]:
    """Return all unfinished tasks, even after repeated manual resumes."""
    return [t for t in journal.tasks if t.status not in (TaskStatus.COMPLETED, TaskStatus.SKIPPED)]


def get_journal_summary(journal: Journal) -> dict[str, int]:
    """Get summary counts by status."""
    summary: dict[str, int] = {
        "total": len(journal.tasks),
        "pending": 0,
        "in_progress": 0,
        "completed": 0,
        "failed": 0,
        "skipped": 0,
    }
    for task in journal.tasks:
        summary[task.status.value] += 1
    return summary
