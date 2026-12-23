"""Tests for ytrix.journal module."""
# this_file: tests/test_journal.py

from pathlib import Path
from unittest.mock import patch

import pytest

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


@pytest.fixture
def temp_journal_dir(tmp_path: Path):
    """Use a temporary directory for journal during tests."""
    with patch("ytrix.journal.get_config_dir", return_value=tmp_path):
        yield tmp_path


class TestTaskStatus:
    """Tests for TaskStatus enum."""

    def test_values(self) -> None:
        """Enum has expected values."""
        assert TaskStatus.PENDING.value == "pending"
        assert TaskStatus.IN_PROGRESS.value == "in_progress"
        assert TaskStatus.COMPLETED.value == "completed"
        assert TaskStatus.FAILED.value == "failed"
        assert TaskStatus.SKIPPED.value == "skipped"


class TestTask:
    """Tests for Task dataclass."""

    def test_default_values(self) -> None:
        """Has correct default values."""
        task = Task(source_playlist_id="PL1", source_title="Test")
        assert task.target_playlist_id is None
        assert task.status == TaskStatus.PENDING
        assert task.error is None
        assert task.error_category is None
        assert task.retry_count == 0
        assert task.videos_added == 0

    def test_to_dict(self) -> None:
        """Serializes to dict correctly."""
        task = Task(
            source_playlist_id="PL1",
            source_title="Test Playlist",
            target_playlist_id="PL2",
            status=TaskStatus.COMPLETED,
            videos_added=5,
        )
        d = task.to_dict()
        assert d["source_playlist_id"] == "PL1"
        assert d["source_title"] == "Test Playlist"
        assert d["target_playlist_id"] == "PL2"
        assert d["status"] == "completed"
        assert d["videos_added"] == 5

    def test_from_dict(self) -> None:
        """Deserializes from dict correctly."""
        d = {
            "source_playlist_id": "PL1",
            "source_title": "Test",
            "target_playlist_id": "PL2",
            "status": "completed",
            "error": None,
            "error_category": "QUOTA_EXCEEDED",
            "retry_count": 2,
            "videos_added": 10,
            "last_updated": "2024-01-01T12:00:00",
            "match_type": "exact",
            "match_playlist_id": "PLexisting",
        }
        task = Task.from_dict(d)
        assert task.source_playlist_id == "PL1"
        assert task.status == TaskStatus.COMPLETED
        assert task.retry_count == 2
        assert task.match_type == "exact"
        assert task.error_category == "QUOTA_EXCEEDED"
        assert not task.create_started
        assert task.skipped_video_ids == []


class TestJournal:
    """Tests for Journal dataclass."""

    def test_to_dict(self) -> None:
        """Serializes to dict correctly."""
        journal = Journal(
            batch_id="batch_123",
            created_at="2024-01-01T12:00:00",
            tasks=[Task(source_playlist_id="PL1", source_title="Test")],
        )
        d = journal.to_dict()
        assert d["batch_id"] == "batch_123"
        assert d["created_at"] == "2024-01-01T12:00:00"
        assert len(d["tasks"]) == 1
        assert d["tasks"][0]["source_playlist_id"] == "PL1"

    def test_from_dict(self) -> None:
        """Deserializes from dict correctly."""
        d = {
            "batch_id": "batch_456",
            "created_at": "2024-01-02T00:00:00",
            "tasks": [
                {"source_playlist_id": "PL1", "source_title": "Test 1"},
                {"source_playlist_id": "PL2", "source_title": "Test 2"},
            ],
        }
        journal = Journal.from_dict(d)
        assert journal.batch_id == "batch_456"
        assert len(journal.tasks) == 2


class TestJournalPersistence:
    """Tests for journal save/load functions."""

    def test_save_and_load(self, temp_journal_dir: Path) -> None:
        """Can save and load journal."""
        journal = Journal(
            batch_id="test_batch",
            created_at="2024-01-01",
            tasks=[
                Task("PL1", "Test", create_started=True),
                Task("PL2", "Copy", skipped_video_ids=["A"]),
            ],
        )
        save_journal(journal)

        loaded = load_journal()
        assert loaded is not None
        assert loaded.batch_id == "test_batch"
        assert loaded.tasks == journal.tasks
        assert (temp_journal_dir / "journal.json").stat().st_mode & 0o777 == 0o600

    def test_load_returns_none_when_missing(self, temp_journal_dir: Path) -> None:
        """Returns None when journal file doesn't exist."""
        assert load_journal() is None

    @pytest.mark.parametrize(
        "contents", ['{"batch_id":', "[]", "{}", '{"batch_id":"b","created_at":"t","tasks":{}}']
    )
    def test_corrupt_journal_blocks_load_and_replacement(
        self, temp_journal_dir: Path, contents: str
    ) -> None:
        """Only a missing journal can be treated as a fresh start on resume."""
        journal_path = temp_journal_dir / "journal.json"
        journal_path.write_text(contents)
        with pytest.raises(ValueError) as error:
            load_journal()
        assert str(journal_path) in str(error.value)
        with pytest.raises(ValueError, match="journal.json"):
            create_journal([("PL2", "New")])
        create_journal([("PL2", "Preview")], preview=True)
        assert journal_path.read_text() == contents

    @pytest.mark.parametrize("operation", ["json.dumps", "os.replace"])
    def test_interrupted_save_preserves_previous_journal(
        self, temp_journal_dir: Path, operation: str
    ) -> None:
        journal = create_journal([("PL1", "Old")])
        path = temp_journal_dir / "journal.json"
        before = path.read_bytes()
        with (
            patch(operation, side_effect=OSError("disk full")),
            pytest.raises(OSError, match="disk full"),
        ):
            update_task(journal, "PL1", target_playlist_id="PLnew")
        assert path.read_bytes() == before
        assert list(temp_journal_dir.iterdir()) == [path]

    def test_fresh_batch_can_replace_valid_unfinished_journal(self, temp_journal_dir: Path) -> None:
        create_journal([("PL1", "Old")])
        new = create_journal([("PL2", "New")])
        assert load_journal() == new

    def test_clear_journal(self, temp_journal_dir: Path) -> None:
        """Clears journal file."""
        journal = Journal(batch_id="test", created_at="2024", tasks=[])
        save_journal(journal)
        assert (temp_journal_dir / "journal.json").exists()

        clear_journal()
        assert not (temp_journal_dir / "journal.json").exists()

    def test_clear_journal_when_missing(self, temp_journal_dir: Path) -> None:
        """Clear doesn't fail when file missing."""
        clear_journal()  # Should not raise


class TestCreateJournal:
    """Tests for create_journal function."""

    def test_creates_journal_with_tasks(self, temp_journal_dir: Path) -> None:
        """Creates journal with tasks from source playlists."""
        sources = [("PL1", "Playlist 1"), ("PL2", "Playlist 2"), ("PL3", "Playlist 3")]
        journal = create_journal(sources)

        assert journal.batch_id.startswith("batch_")
        assert len(journal.tasks) == 3
        assert journal.tasks[0].source_playlist_id == "PL1"
        assert journal.tasks[0].source_title == "Playlist 1"
        assert journal.tasks[0].status == TaskStatus.PENDING


class TestUpdateTask:
    """Tests for update_task function."""

    def test_updates_status(self, temp_journal_dir: Path) -> None:
        """Updates task status."""
        journal = create_journal([("PL1", "Test")])
        update_task(journal, "PL1", status=TaskStatus.COMPLETED)

        assert journal.tasks[0].status == TaskStatus.COMPLETED

    def test_updates_target_playlist(self, temp_journal_dir: Path) -> None:
        """Updates target playlist ID."""
        journal = create_journal([("PL1", "Test")])
        update_task(journal, "PL1", target_playlist_id="PLnew")

        assert journal.tasks[0].target_playlist_id == "PLnew"

    def test_increments_retry(self, temp_journal_dir: Path) -> None:
        """Increments retry count."""
        journal = create_journal([("PL1", "Test")])
        update_task(journal, "PL1", increment_retry=True)
        update_task(journal, "PL1", increment_retry=True)

        assert journal.tasks[0].retry_count == 2

    def test_saves_after_update(self, temp_journal_dir: Path) -> None:
        """Saves journal after each update."""
        journal = create_journal([("PL1", "Test")])
        update_task(journal, "PL1", videos_added=5)

        # Load fresh from disk
        loaded = load_journal()
        assert loaded is not None
        assert loaded.tasks[0].videos_added == 5

    def test_updates_error(self, temp_journal_dir: Path) -> None:
        """Updates error field."""
        journal = create_journal([("PL1", "Test")])
        update_task(journal, "PL1", error="Network timeout")

        assert journal.tasks[0].error == "Network timeout"

    def test_updates_match_type(self, temp_journal_dir: Path) -> None:
        """Updates match_type field."""
        journal = create_journal([("PL1", "Test")])
        update_task(journal, "PL1", match_type="exact")

        assert journal.tasks[0].match_type == "exact"

    def test_updates_match_playlist_id(self, temp_journal_dir: Path) -> None:
        """Updates match_playlist_id field."""
        journal = create_journal([("PL1", "Test")])
        update_task(journal, "PL1", match_playlist_id="PLexisting123")

        assert journal.tasks[0].match_playlist_id == "PLexisting123"

    def test_updates_error_category(self, temp_journal_dir: Path) -> None:
        """Updates error_category field."""
        journal = create_journal([("PL1", "Test")])
        update_task(
            journal,
            "PL1",
            status=TaskStatus.FAILED,
            error="Quota exceeded",
            error_category="QUOTA_EXCEEDED",
        )

        assert journal.tasks[0].error_category == "QUOTA_EXCEEDED"
        assert journal.tasks[0].error == "Quota exceeded"

        # Verify persistence
        loaded = load_journal()
        assert loaded is not None
        assert loaded.tasks[0].error_category == "QUOTA_EXCEEDED"


class TestGetPendingTasks:
    """Tests for get_pending_tasks function."""

    def test_returns_pending_tasks(self, temp_journal_dir: Path) -> None:
        """Returns tasks with pending status."""
        journal = create_journal([("PL1", "T1"), ("PL2", "T2"), ("PL3", "T3")])
        update_task(journal, "PL2", status=TaskStatus.COMPLETED)

        pending = get_pending_tasks(journal)
        assert len(pending) == 2
        assert {t.source_playlist_id for t in pending} == {"PL1", "PL3"}

    def test_returns_failed_with_retries(self, temp_journal_dir: Path) -> None:
        """Returns failed tasks that can be retried."""
        journal = create_journal([("PL1", "T1")])
        update_task(journal, "PL1", status=TaskStatus.FAILED)

        pending = get_pending_tasks(journal)
        assert len(pending) == 1

    def test_explicit_resume_includes_repeated_failures(self, temp_journal_dir: Path) -> None:
        """A previous run's retry budget cannot disable a later resume."""
        journal = create_journal([("PL1", "T1")])
        for _ in range(3):
            update_task(
                journal,
                "PL1",
                status=TaskStatus.FAILED,
                error_category="NETWORK_ERROR",
                increment_retry=True,
            )

        assert get_pending_tasks(journal) == journal.tasks


class TestGetJournalSummary:
    """Tests for get_journal_summary function."""

    def test_counts_by_status(self, temp_journal_dir: Path) -> None:
        """Returns correct counts by status."""
        journal = create_journal(
            [
                ("PL1", "T1"),
                ("PL2", "T2"),
                ("PL3", "T3"),
                ("PL4", "T4"),
            ]
        )
        update_task(journal, "PL1", status=TaskStatus.COMPLETED)
        update_task(journal, "PL2", status=TaskStatus.FAILED)
        update_task(journal, "PL3", status=TaskStatus.SKIPPED)

        summary = get_journal_summary(journal)

        assert summary["total"] == 4
        assert summary["pending"] == 1
        assert summary["completed"] == 1
        assert summary["failed"] == 1
        assert summary["skipped"] == 1


def test_unknown_source_leaves_saved_tasks_unchanged():
    journal = create_journal([("PL1", "Original")])
    before = journal.to_dict()
    update_task(journal, "PL2", status=TaskStatus.COMPLETED, increment_retry=True)
    assert load_journal().to_dict() == before
