"""Tests for batch CLI behaviour."""
# this_file: tests/test_cli_batch.py

import json
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from google.oauth2.credentials import Credentials

from tests.conftest import make_http_error
from tests.test_batch_resume import write_config
from ytrix import journal, projects, quota
from ytrix.__main__ import YtrixCLI
from ytrix.config import load_config

pytest_plugins = ["tests.cli_fixtures"]


class TestJournalStatus:
    """Tests for journal_status command."""

    def test_journal_status_no_journal(self, cli: YtrixCLI, capsys, tmp_path: Path) -> None:
        """Shows message when no journal exists."""
        with patch("ytrix.cli.batch.load_journal", return_value=None):
            cli.journal_status()
        captured = capsys.readouterr()
        assert "No journal found" in captured.out

    def test_journal_status_json_no_journal(self, cli_json: YtrixCLI, capsys) -> None:
        """JSON output when no journal exists."""
        import json as json_mod

        with patch("ytrix.cli.batch.load_journal", return_value=None):
            cli_json.journal_status()
        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["exists"] is False

    def test_journal_status_shows_summary(self, cli: YtrixCLI, capsys) -> None:
        """Shows journal summary when journal exists."""
        from ytrix.journal import Journal, Task, TaskStatus

        journal = Journal(
            batch_id="test_batch",
            created_at="2024-01-01T00:00:00",
            tasks=[
                Task(source_playlist_id="PL1", source_title="Test1", status=TaskStatus.COMPLETED),
                Task(source_playlist_id="PL2", source_title="Test2", status=TaskStatus.PENDING),
            ],
        )
        with patch("ytrix.cli.batch.load_journal", return_value=journal):
            cli.journal_status()
        captured = capsys.readouterr()
        assert "test_batch" in captured.out
        assert "Total: 2" in captured.out
        assert "Completed: 1" in captured.out
        assert "Pending: 1" in captured.out

    def test_journal_status_json(self, cli_json: YtrixCLI, capsys) -> None:
        """JSON output includes full journal data."""
        import json as json_mod

        from ytrix.journal import Journal, Task, TaskStatus

        journal = Journal(
            batch_id="test_batch",
            created_at="2024-01-01T00:00:00",
            tasks=[
                Task(source_playlist_id="PL1", source_title="Test1", status=TaskStatus.COMPLETED),
            ],
        )
        with patch("ytrix.cli.batch.load_journal", return_value=journal):
            cli_json.journal_status()
        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["batch_id"] == "test_batch"
        assert len(parsed["tasks"]) == 1
        assert parsed["summary"]["completed"] == 1

    def test_journal_status_clear(self, cli: YtrixCLI, capsys) -> None:
        """--clear flag clears the journal."""
        with patch("ytrix.cli.batch.clear_journal") as mock_clear:
            cli.journal_status(clear=True)
        mock_clear.assert_called_once()
        captured = capsys.readouterr()
        assert "Journal cleared" in captured.out

    def test_journal_status_clear_json(self, cli_json: YtrixCLI, capsys) -> None:
        """JSON output when clearing journal."""
        import json as json_mod

        with patch("ytrix.cli.batch.clear_journal"):
            cli_json.journal_status(clear=True)
        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["cleared"] is True

    def test_journal_status_shows_failed_tasks(self, cli: YtrixCLI, capsys) -> None:
        """Shows details of failed tasks."""
        from ytrix.journal import Journal, Task, TaskStatus

        journal = Journal(
            batch_id="test_batch",
            created_at="2024-01-01T00:00:00",
            tasks=[
                Task(
                    source_playlist_id="PL1",
                    source_title="Failed Task",
                    status=TaskStatus.FAILED,
                    error="API error",
                    retry_count=2,
                ),
            ],
        )
        with patch("ytrix.cli.batch.load_journal", return_value=journal):
            cli.journal_status()
        captured = capsys.readouterr()
        assert "Failed tasks:" in captured.out
        assert "Failed Task" in captured.out
        assert "API error" in captured.out
        assert "Retries: 2" in captured.out

    def test_journal_status_pending_only(self, cli: YtrixCLI, capsys) -> None:
        """--pending-only filters to incomplete tasks."""
        from ytrix.journal import Journal, Task, TaskStatus

        journal = Journal(
            batch_id="test_batch",
            created_at="2024-01-01T00:00:00",
            tasks=[
                Task(source_playlist_id="PL1", source_title="Done", status=TaskStatus.COMPLETED),
                Task(
                    source_playlist_id="PL2", source_title="Pending Task", status=TaskStatus.PENDING
                ),
                Task(
                    source_playlist_id="PL3", source_title="Failed Task", status=TaskStatus.FAILED
                ),
            ],
        )
        with patch("ytrix.cli.batch.load_journal", return_value=journal):
            cli.journal_status(pending_only=True)
        captured = capsys.readouterr()
        assert "Pending tasks:" in captured.out
        assert "Pending Task" in captured.out

    def test_journal_status_pending_only_json(self, cli_json: YtrixCLI, capsys) -> None:
        """JSON output with --pending-only filters tasks."""
        import json as json_mod

        from ytrix.journal import Journal, Task, TaskStatus

        journal = Journal(
            batch_id="test_batch",
            created_at="2024-01-01T00:00:00",
            tasks=[
                Task(source_playlist_id="PL1", source_title="Done", status=TaskStatus.COMPLETED),
                Task(source_playlist_id="PL2", source_title="Pending", status=TaskStatus.PENDING),
            ],
        )
        with patch("ytrix.cli.batch.load_journal", return_value=journal):
            cli_json.journal_status(pending_only=True)
        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["pending_only"] is True
        assert len(parsed["tasks"]) == 1
        assert parsed["tasks"][0]["source_title"] == "Pending"


@pytest.fixture
def batch_api(mock_youtube_client):
    with (
        patch("ytrix.extractor.YoutubeDL") as downloader,
        patch("googleapiclient.discovery.build", return_value=mock_youtube_client),
        patch(
            "ytrix.auth.InstalledAppFlow.run_local_server",
            return_value=Credentials(
                "token",
                refresh_token="refresh",
                client_id="id",
                client_secret="secret",
                expiry=datetime(2099, 1, 1),
            ),
        ),
    ):
        extract = downloader.return_value.__enter__.return_value.extract_info
        extract.side_effect = [RuntimeError("gone"), playlist(4), {"entries": []}]
        mock_youtube_client.reset_mock()
        yield extract, mock_youtube_client


def playlist(count: int) -> dict:
    return {"title": "Source", "entries": [{"id": f"v{i}"} for i in range(count)]}


@pytest.mark.parametrize("contents", ["", "# ignored\n\n# another"])
def test_empty_batch_rejected(isolated_home, contents):
    path = write_config(isolated_home, 2)
    Path(path).write_text(contents)
    with pytest.raises(ValueError, match="No playlist URLs"):
        YtrixCLI().plists2mlists(path)
    assert journal.load_journal() is None


@pytest.mark.parametrize("json_output", [True, False])
def test_preview_after_missing_journal(batch_api, isolated_home, json_output, capsys):
    path = write_config(isolated_home, 2)
    Path(path).write_text("PLgone\nPLsource")
    result = YtrixCLI(json_output=json_output).plists2mlists(path, resume=True, dry_run=True)
    out = capsys.readouterr().out
    if json_output:
        assert json.loads(out) == result
        assert result["dry_run"] and result["quota_estimate"]["total"] == 250
        assert [t["source_playlist_id"] for t in result["tasks"]] == ["PLgone", "PLsource"]
        assert result["tasks"][0]["status"] == "failed"
    else:
        assert "No journal found, starting fresh" in out
        assert "Failed to extract PLgone: gone" in out
        assert "Would create: 1 playlists" in out
    batch_api[1].playlists().insert.assert_not_called()


@pytest.mark.parametrize("count", [1, 2])
def test_quota_shortage_preview(batch_api, isolated_home, count, capsys):
    path = write_config(isolated_home, count)
    batch_api[0].side_effect = [playlist(4), {"entries": []}]
    if count == 2:
        manager = projects.get_project_manager(load_config())
        manager.mark_exhausted()
        manager.select_project("p1")
        manager.record_quota(9900)
    else:
        quota.record_quota("playlists.insert", 9900)
    YtrixCLI().plists2mlists(path, dry_run=True)
    out = capsys.readouterr().out
    assert "Shortage: 150 units" in out
    assert ("EXHAUSTED" if count == 2 else "Warning:") in out


@pytest.mark.parametrize("matched", [3, 4])
def test_dedup_skips_existing_videos(batch_api, isolated_home, matched, capsys):
    path = write_config(isolated_home, 2)
    extract, client = batch_api
    extract.side_effect = [playlist(4), {"entries": [{"id": "PLtarget"}]}, playlist(matched)]
    items = client.playlistItems()
    items.list().execute.return_value = {
        "items": [
            {"id": str(i), "snippet": {"resourceId": {"videoId": f"v{i}"}}} for i in range(matched)
        ]
    }
    YtrixCLI(throttle=0).plists2mlists(path)
    out = capsys.readouterr().out
    assert "Batch complete!" in out
    client.playlists().insert.assert_not_called()
    if matched == 3:
        assert "Updated: https://youtube.com/playlist?list=PLtarget (+1 videos)" in out
        items.insert.assert_called_once()
        snippet = items.insert.call_args.kwargs["body"]["snippet"]
        assert (snippet["playlistId"], snippet["resourceId"]["videoId"]) == ("PLtarget", "v3")
    else:
        items.insert.assert_not_called()
    assert journal.load_journal() is None


@pytest.mark.parametrize("step", ["create", "add", "read"])
def test_rate_limit_rotation(batch_api, isolated_home, step, rate_limit_error, capsys):
    path = write_config(isolated_home, 2)
    extract, client = batch_api
    extract.side_effect = [playlist(1), {"entries": []}]
    create = client.playlists().insert().execute
    add = client.playlistItems().insert().execute
    if step == "create":
        create.side_effect = [rate_limit_error, {"id": "PLnew"}]
    elif step == "add":
        add.side_effect = [rate_limit_error, {"id": "item"}]
    else:
        batch = journal.create_journal([("PLsource", "Source")])
        journal.update_task(batch, "PLsource", target_playlist_id="PLexisting")
        client.playlistItems().list().execute.side_effect = [rate_limit_error, {"items": []}]
    YtrixCLI(throttle=0).plists2mlists(path, resume=step == "read")
    out = capsys.readouterr().out
    assert "'p1' (rate limit" in out
    assert "Batch complete!" in out
    assert create.call_count == {"create": 2, "add": 1, "read": 0}[step]
    assert add.call_count == (2 if step == "add" else 1)
    assert projects.get_project_manager().current_project.name == "p1"
    assert journal.load_journal() is None


def test_resume_unavailable_source_stays_pending(batch_api, isolated_home, capsys):
    path = write_config(isolated_home, 2)
    batch = journal.create_journal([("PLgone", "Gone")])
    YtrixCLI().plists2mlists(path, resume=True)
    out = capsys.readouterr().out
    assert f"Resuming batch: {batch.batch_id}" in out
    assert "Batch incomplete: 1 pending" in out
    task = journal.load_journal().tasks[0]
    assert (task.source_playlist_id, task.status, task.error) == ("PLgone", "pending", "gone")
    batch_api[1].playlists().insert.assert_not_called()


@pytest.mark.parametrize("quota_failure", [True, False])
def test_batch_error_stops_only_on_quota(
    batch_api, isolated_home, quota_failure, quota_exceeded_error, bad_request_error, capsys
):
    path = write_config(isolated_home, 2)
    Path(path).write_text("PLfirst\nPLsecond")
    extract, client = batch_api
    extract.side_effect = [playlist(1), playlist(1), {"entries": []}]
    create = client.playlists().insert().execute
    create.side_effect = (
        [quota_exceeded_error] * 2 if quota_failure else [bad_request_error, {"id": "PLnew"}]
    )
    YtrixCLI(throttle=0).plists2mlists(path)
    out = capsys.readouterr().out
    assert "1 failed" in out and "Use --resume" in out
    first, second = journal.load_journal().tasks
    assert first.status == journal.TaskStatus.FAILED and first.retry_count == 1
    if quota_failure:
        assert "quota rotation" in out
        assert second.status == journal.TaskStatus.PENDING
        client.playlistItems().insert.assert_not_called()
    else:
        assert second.status == journal.TaskStatus.COMPLETED
        client.playlistItems().insert.assert_called_once()
    YtrixCLI().journal_status(pending_only=True)
    assert ("Pending tasks:" in capsys.readouterr().out) == quota_failure


def test_skipped_video_does_not_prevent_later_insert(
    batch_api: tuple[MagicMock, MagicMock], isolated_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_config(isolated_home, 2)
    extract, client = batch_api
    extract.side_effect = [playlist(2), {"entries": []}]
    insert = client.playlistItems().insert
    insert().execute.side_effect = [make_http_error(404, "videoNotFound"), {"id": "item"}]
    result = YtrixCLI(throttle=0, json_output=True).plists2mlists(path)
    assert json.loads(capsys.readouterr().out) == result
    assert result["tasks"][0]["videos_added"] == 1
    assert insert.call_args.kwargs["body"]["snippet"]["resourceId"]["videoId"] == "v1"


def test_single_project_affordable_preview(batch_api, isolated_home, capsys):
    path = write_config(isolated_home, 1)
    batch_api[0].side_effect = [playlist(1), {"entries": []}]
    YtrixCLI().plists2mlists(path, dry_run=True)
    out = capsys.readouterr().out
    assert "Estimated API quota: 100 units" in out and "Shortage:" not in out


@pytest.mark.parametrize("resume", [False, True])
def test_rotation_budget_bounds_retries_after_cooldown(
    batch_api, isolated_home, rate_limit_error, resume
):
    path = write_config(isolated_home, 2)
    extract, client = batch_api
    extract.side_effect = [playlist(1), {"entries": []}]
    if resume:
        batch = journal.create_journal([("PLsource", "Source")])
        journal.update_task(batch, "PLsource", target_playlist_id="PLexisting")
        request = client.playlistItems().list().execute
    else:
        request = client.playlists().insert().execute
    request.side_effect = rate_limit_error
    # Each API call takes longer than the previous project's cooldown.
    with patch("ytrix.projects.time") as clock:
        clock.monotonic.side_effect = range(100, 10000, 100)
        result = YtrixCLI(json_output=True, throttle=0).plists2mlists(path, resume=resume)
    task = journal.load_journal().tasks[0]
    assert result["tasks"] == [task.to_dict()]
    assert request.call_count == 3
    assert task.status == journal.TaskStatus.FAILED
    assert task.error_category == "RATE_LIMITED"
    assert not task.create_started
    assert task.target_playlist_id == ("PLexisting" if resume else None)
    client.playlistItems().insert.assert_not_called()
