"""End-to-end tests of interrupted batch copies against a fake YouTube service."""
# this_file: tests/test_batch_resume.py

import json
from collections import defaultdict
from pathlib import Path
from typing import Any
from unittest.mock import Mock, patch

import pytest

from tests.conftest import make_http_error
from ytrix import journal, projects
from ytrix.__main__ import YtrixCLI
from ytrix.models import Playlist, Video

SOURCE = Playlist(
    id="PLsource",
    title="Source",
    videos=[Video(id=f"v{i}", title=f"V{i}", channel="C", position=i) for i in range(4)],
)


class FakeYouTube:
    """In-memory playlists; raises the queued error on the n-th video insert."""

    def __init__(self) -> None:
        self.playlists: dict[str, list[str]] = defaultdict(list)
        self.calls: list[tuple[str, str]] = []
        self.inserts = 0
        self.errors: dict[int, BaseException] = {}

    def create(self, client: str, title: str, *_args: Any) -> str:
        self.calls.append((client, "create"))
        playlist_id = f"PLnew{len(self.playlists)}"
        self.playlists[playlist_id] = []
        return playlist_id

    def add(self, client: str, playlist_id: str, video_id: str) -> str:
        self.calls.append((client, video_id))
        self.inserts += 1
        if error := self.errors.pop(self.inserts, None):
            raise error
        self.playlists[playlist_id].append(video_id)
        return "item"

    def videos(self, client: str, playlist_id: str) -> list[Video]:
        self.calls.append((client, "read"))
        return [Video(id=v, title=v, channel="", position=0) for v in self.playlists[playlist_id]]


@pytest.fixture
def youtube(monkeypatch: pytest.MonkeyPatch) -> FakeYouTube:
    fake = FakeYouTube()
    monkeypatch.setattr("ytrix.api.create_playlist_raw", fake.create)
    monkeypatch.setattr("ytrix.api.add_video_to_playlist_raw", fake.add)
    monkeypatch.setattr("ytrix.api.get_playlist_videos", fake.videos)
    monkeypatch.setattr("ytrix.api.get_youtube_client", lambda _config: "legacy")
    monkeypatch.setattr(
        "ytrix.projects.ProjectManager.get_client", lambda manager: manager.current_project.name
    )
    monkeypatch.setattr("ytrix.extractor.extract_playlist", lambda _url: SOURCE)
    monkeypatch.setattr("ytrix.cli.batch.load_target_playlists_with_videos", lambda _channel: [])
    return fake


def write_config(home: Path, project_count: int) -> str:
    """Write config.toml with that many projects, and return a playlist list file."""
    (home / ".ytrix").mkdir()
    entries = "".join(
        f'[[projects]]\nname = "p{i}"\nclient_id = "i"\nclient_secret = "s"\n'
        for i in range(project_count)
    )
    (home / ".ytrix" / "config.toml").write_text(f'channel_id = "UC1"\n{entries}')
    playlist_file = home / "playlists.txt"
    playlist_file.write_text("PLsource\n")
    return str(playlist_file)


ALL_VIDEOS = {"PLnew0": ["v0", "v1", "v2", "v3"]}


def test_resume_after_quota_exhaustion_continues_the_same_playlist(youtube, isolated_home, capsys):
    path = write_config(isolated_home, 1)
    youtube.errors[3] = make_http_error(403, "quotaExceeded")

    YtrixCLI(json_output=True).plists2mlists(path)
    assert youtube.playlists == {"PLnew0": ["v0", "v1"]}
    task = json.loads(capsys.readouterr().out)["tasks"][0]
    assert (task["status"], task["target_playlist_id"]) == ("failed", "PLnew0")

    YtrixCLI(json_output=True).plists2mlists(path, resume=True)
    assert youtube.playlists == ALL_VIDEOS
    assert journal.load_journal() is None


@pytest.mark.parametrize("error", [(403, "quotaExceeded"), (429, "rateLimitExceeded")])
def test_project_switch_finishes_the_interrupted_playlist_in_the_same_run(
    youtube, isolated_home, capsys, error
):
    path = write_config(isolated_home, 2)
    youtube.errors[3] = make_http_error(*error)

    YtrixCLI(json_output=True).plists2mlists(path)

    assert youtube.playlists == ALL_VIDEOS
    assert json.loads(capsys.readouterr().out)["summary"]["completed"] == 1
    assert projects.get_project_manager().current_project.name == "p1"
    assert youtube.calls == [
        ("p0", "create"),
        ("p0", "v0"),
        ("p0", "v1"),
        ("p0", "v2"),
        ("p1", "read"),
        ("p1", "v2"),
        ("p1", "v3"),
    ]


def test_batch_stops_when_every_project_is_exhausted(youtube, isolated_home, capsys):
    path = write_config(isolated_home, 2)
    youtube.errors = {n: make_http_error(403, "quotaExceeded") for n in range(3, 20)}

    YtrixCLI(json_output=True).plists2mlists(path)

    assert youtube.playlists == {"PLnew0": ["v0", "v1"]}
    assert json.loads(capsys.readouterr().out)["summary"]["failed"] == 1


@pytest.mark.parametrize("error", [(403, "quotaExceeded"), (429, "rateLimitExceeded")])
def test_explicit_project_stops_batch_without_rotation(
    youtube: FakeYouTube, isolated_home: Path, error: tuple[int, str]
) -> None:
    path = write_config(isolated_home, 2)
    Path(path).write_text("PLsource\nPLother")
    cli = YtrixCLI(json_output=True, project="p1")
    with (
        patch(
            "ytrix.extractor.extract_playlist", side_effect=[SOURCE, Playlist("PLother", "Other")]
        ),
        patch(
            "ytrix.api.create_playlist_raw", side_effect=[make_http_error(*error), "PLwrong"]
        ) as create,
    ):
        cli.plists2mlists(path)
    assert [call.args[0] for call in create.call_args_list] == ["p1"]
    assert not youtube.calls
    assert [t.status for t in journal.load_journal().tasks] == ["failed", "pending"]


def test_resume_after_the_process_was_killed(youtube, isolated_home):
    path = write_config(isolated_home, 1)
    youtube.errors[3] = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        YtrixCLI(json_output=True).plists2mlists(path)

    YtrixCLI(json_output=True).plists2mlists(path, resume=True)

    assert youtube.playlists == ALL_VIDEOS


def test_api_usage_is_persisted_for_the_active_project(isolated_home, capsys):
    from ytrix import quota

    write_config(isolated_home, 2)
    from ytrix.config import load_config

    cli = YtrixCLI(json_output=True, project="p1")
    manager = projects.get_project_manager(load_config())
    manager._client = object()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            "ytrix.projects.ProjectManager.get_client", lambda manager: manager.current_project.name
        )
        cli._get_youtube_client(load_config())
    quota.record_quota("playlists.insert")
    quota.record_quota("playlistItems.list")

    projects.reset_project_manager()  # a new process reads the state back from disk
    cli.projects()
    used = {p["name"]: p["quota_used"] for p in json.loads(capsys.readouterr().out)["projects"]}
    assert used == {"p0": 0, "p1": 51}


def test_dry_run_keeps_the_journal_of_an_interrupted_batch(
    youtube: FakeYouTube, isolated_home: Path
) -> None:
    path = write_config(isolated_home, 1)
    youtube.errors[3] = make_http_error(403, "quotaExceeded")
    YtrixCLI(json_output=True).plists2mlists(path)
    before = journal.get_journal_path().read_text()

    YtrixCLI(json_output=True).plists2mlists(path, dry_run=True)
    assert journal.get_journal_path().read_text() == before

    YtrixCLI(json_output=True).plists2mlists(path, resume=True)
    assert youtube.playlists == ALL_VIDEOS


def test_failed_fresh_batch_keeps_unfinished_journal(
    youtube: FakeYouTube, isolated_home: Path
) -> None:
    path = write_config(isolated_home, 1)
    batch = journal.create_journal([("PLold", "Old")])
    journal.update_task(batch, "PLold", target_playlist_id="PLrecover")
    before = journal.get_journal_path().read_bytes()
    with (
        patch("ytrix.extractor.extract_playlist", side_effect=TimeoutError("timeout")),
        pytest.raises(ValueError, match="unfinished journal"),
    ):
        YtrixCLI(json_output=True).plists2mlists(path)
    assert journal.get_journal_path().read_bytes() == before
    assert not youtube.calls


def test_resumed_extraction_failure_records_latest_error(
    youtube: FakeYouTube, isolated_home: Path
) -> None:
    path = write_config(isolated_home, 1)
    cli = YtrixCLI(json_output=True)
    with patch(
        "ytrix.extractor.extract_playlist", side_effect=[TimeoutError("first"), OSError("next")]
    ):
        cli.plists2mlists(path)
        result = cli.plists2mlists(path, resume=True)
    assert result["tasks"][0]["error"] == "next"
    assert journal.load_journal().tasks[0].error == "next"
    assert not youtube.calls


@pytest.mark.parametrize("partial", [True, False])
def test_missing_target_requires_explicit_retry(
    youtube: FakeYouTube, isolated_home: Path, partial: bool
) -> None:
    path = write_config(isolated_home, 1)
    batch = journal.create_journal([("PLsource", "Source")])
    journal.update_task(
        batch,
        "PLsource",
        target_playlist_id="PLgone",
        videos_added=2,
        match_type="partial" if partial else "none",
        match_playlist_id="PLgone" if partial else None,
    )
    cli = YtrixCLI(json_output=True)
    with patch(
        "ytrix.api.get_playlist_videos", side_effect=make_http_error(404, "playlistNotFound")
    ):
        result = cli.plists2mlists(path, resume=True)
        assert not youtube.calls
        assert journal.load_journal().tasks[0].target_playlist_id == "PLgone"
        assert "--retry-uncertain" in result["tasks"][0]["error"]
        assert result["tasks"][0]["error_category"] == "NOT_FOUND"
        result = cli.plists2mlists(path, resume=True, retry_uncertain=True)
    assert youtube.playlists == ALL_VIDEOS
    task = result["tasks"][0]
    assert task["target_playlist_id"] == "PLnew0"
    assert task["match_playlist_id"] is None and task["match_type"] == "none"
    assert task["videos_added"] == len(SOURCE.videos)
    assert journal.load_journal() is None


def test_target_read_timeout_never_replaces_playlist(
    youtube: FakeYouTube, isolated_home: Path
) -> None:
    path = write_config(isolated_home, 1)
    batch = journal.create_journal([("PLsource", "Source")])
    journal.update_task(batch, "PLsource", target_playlist_id="PLexisting")
    with patch("ytrix.api.get_playlist_videos", side_effect=TimeoutError("timeout")):
        YtrixCLI(json_output=True).plists2mlists(path, resume=True, retry_uncertain=True)
    assert not youtube.calls
    task = journal.load_journal().tasks[0]
    assert (task.target_playlist_id, task.error) == ("PLexisting", "timeout")


def test_interrupted_source_unavailable_keeps_journal(
    youtube: FakeYouTube, isolated_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_config(isolated_home, 1)
    batch = journal.create_journal([("PLsource", "Source")])
    journal.update_task(batch, "PLsource", status=journal.TaskStatus.IN_PROGRESS)
    with patch("ytrix.extractor.extract_playlist", side_effect=ValueError("gone")):
        YtrixCLI().plists2mlists(path, resume=True)
    task = journal.load_journal().tasks[0]
    assert (task.source_playlist_id, task.status, task.error) == ("PLsource", "in_progress", "gone")
    assert "1 in progress" in capsys.readouterr().out
    assert not youtube.calls


def test_duplicate_sources_keep_first(youtube: FakeYouTube, isolated_home: Path) -> None:
    path = write_config(isolated_home, 1)
    Path(path).write_text("PLsource\nPLsource\nhttps://youtube.com/playlist?list=PLsource\n")
    with patch("ytrix.extractor.extract_playlist", return_value=SOURCE) as extract:
        result = YtrixCLI(json_output=True).plists2mlists(path)
    assert youtube.playlists == ALL_VIDEOS
    assert result["summary"]["total"] == 1
    extract.assert_called_once_with("PLsource")


@pytest.mark.parametrize("error", [make_http_error(429), make_http_error(503), OSError("lost")])
def test_transient_insert_resumes_only_missing(
    youtube: FakeYouTube, isolated_home: Path, error: BaseException
) -> None:
    path = write_config(isolated_home, 1)
    youtube.errors[2] = error
    cli = YtrixCLI(json_output=True)
    result = cli.plists2mlists(path)
    assert result["summary"]["failed"] == 1
    assert journal.load_journal().tasks[0].target_playlist_id == "PLnew0"
    cli.plists2mlists(path, resume=True)
    assert youtube.playlists == ALL_VIDEOS
    assert journal.load_journal() is None


@pytest.mark.parametrize("json_output", [True, False])
def test_permanent_skips_reported_on_resume(
    youtube: FakeYouTube, isolated_home: Path, json_output: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_config(isolated_home, 1)
    youtube.errors = {
        1: make_http_error(404, "videoNotFound"),
        2: make_http_error(400, "videoAlreadyInPlaylist"),
        3: make_http_error(400, "invalidVideoId"),
        4: TimeoutError(),
    }
    cli = YtrixCLI(json_output=json_output)
    cli.plists2mlists(path)
    skipped = ["v0", "v1", "v2"]
    assert journal.load_journal().tasks[0].skipped_video_ids == skipped
    capsys.readouterr()
    result = cli.plists2mlists(path, resume=True)
    out = capsys.readouterr().out
    if json_output:
        assert json.loads(out) == result
        assert result["summary"]["videos_skipped"] == 3
        assert result["tasks"][0]["skipped_video_ids"] == skipped
    else:
        assert "Skipped 3 videos: v0, v1, v2" in out
    assert youtube.playlists == {"PLnew0": ["v3"]}
    assert journal.load_journal() is None


@pytest.mark.parametrize("partial", [False, True])
def test_repeated_video_resume_counts_occurrences(
    youtube: FakeYouTube, isolated_home: Path, monkeypatch: pytest.MonkeyPatch, partial: bool
) -> None:
    path = write_config(isolated_home, 1)
    source = Playlist("PLsource", "Source", videos=[SOURCE.videos[i] for i in [0, 0, 1, 2, 3, 3]])
    monkeypatch.setattr("ytrix.extractor.extract_playlist", lambda url: source)
    if partial:
        target = Playlist("PLexisting", "Other", videos=SOURCE.videos[:3])
        youtube.playlists[target.id] = ["v0", "v1", "v2"]
        monkeypatch.setattr("ytrix.cli.batch.load_target_playlists_with_videos", lambda _: [target])
    else:
        youtube.errors[2] = KeyboardInterrupt()
        with pytest.raises(KeyboardInterrupt):
            YtrixCLI().plists2mlists(path)
    YtrixCLI().plists2mlists(path, resume=not partial)
    assert list(youtube.playlists.values()) == [
        ["v0", "v1", "v2", "v3"] if partial else ["v0", "v0", "v1", "v2", "v3", "v3"]
    ]


def test_failed_target_checkpoint_stops_batch(
    youtube: FakeYouTube, isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_config(isolated_home, 1)
    save = journal.save_journal

    def disk_full(batch: journal.Journal) -> None:
        if batch.tasks[0].target_playlist_id:
            raise OSError("disk full")
        save(batch)

    monkeypatch.setattr(journal, "save_journal", disk_full)
    with patch("ytrix.api.BatchOperationHandler.handle_error") as handler:
        with pytest.raises(OSError, match="disk full"):
            YtrixCLI().plists2mlists(path)
        handler.assert_not_called()
    assert youtube.calls == [("p0", "create")]
    assert journal.load_journal().tasks[0].create_started


@pytest.mark.parametrize("error", [KeyboardInterrupt(), OSError("lost"), make_http_error(503)])
def test_ambiguous_create_requires_title_check(
    youtube: FakeYouTube, isolated_home: Path, error: BaseException
) -> None:
    path = write_config(isolated_home, 2)
    cli = YtrixCLI(json_output=True)
    with patch("ytrix.api.create_playlist_raw", side_effect=error) as create:
        if isinstance(error, KeyboardInterrupt):
            with pytest.raises(KeyboardInterrupt):
                cli.plists2mlists(path)
        else:
            cli.plists2mlists(path)
        create.assert_called_once()
    assert journal.load_journal().tasks[0].create_started
    copies = [Playlist("PL1", "Source"), Playlist("PL2", "Source"), Playlist("PL3", "source")]
    with patch("ytrix.api.list_my_playlists", return_value=copies) as listing:
        result = cli.plists2mlists(path, resume=True)
        listing.assert_called_once_with("p0")
        message = result["tasks"][0]["error"]
        assert "list=PL1" in message and "list=PL2" in message and "list=PL3" not in message
        assert "original account" in message and "--retry-uncertain" in message
        assert not youtube.calls
        assert journal.load_journal().tasks[0].create_started
        listing.return_value = copies[2:]
        cli.plists2mlists(path, resume=True, retry_uncertain=True)
    assert youtube.playlists == ALL_VIDEOS


def test_legacy_interrupted_create_checks_original_title(
    youtube: FakeYouTube, isolated_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_config(isolated_home, 1)
    batch = journal.create_journal([("PLsource", "Original")])
    journal.update_task(batch, "PLsource", status=journal.TaskStatus.IN_PROGRESS)
    with patch("ytrix.api.list_my_playlists", return_value=[Playlist("PLstray", "Original")]):
        YtrixCLI().plists2mlists(path, resume=True)
    assert not youtube.calls
    assert "list=PLstray" in capsys.readouterr().err
    assert journal.load_journal().tasks[0].create_started


def test_rotation_budget_checked_before_switch(
    youtube: FakeYouTube, isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_config(isolated_home, 2)
    rotate = Mock(return_value=True)
    monkeypatch.setattr(projects.ProjectManager, "handle_rate_limited", rotate)
    youtube.errors = {n: make_http_error(429) for n in range(1, 10)}
    result = YtrixCLI(json_output=True).plists2mlists(path)
    assert rotate.call_count == 2
    assert youtube.inserts == 3
    assert result["summary"]["failed"] == 1
    assert journal.load_journal().tasks[0].target_playlist_id == "PLnew0"


def test_failed_title_lookup_preserves_intent(youtube: FakeYouTube, isolated_home: Path) -> None:
    path = write_config(isolated_home, 1)
    batch = journal.create_journal([("PLsource", "Source")])
    journal.update_task(batch, "PLsource", status=journal.TaskStatus.IN_PROGRESS)
    with patch("ytrix.api.list_my_playlists", side_effect=make_http_error(403, "quotaExceeded")):
        YtrixCLI().plists2mlists(path, resume=True)
    assert not youtube.calls
    assert journal.load_journal().tasks[0].create_started


def test_duplicate_journal_resumes_first_task_only(
    youtube: FakeYouTube, isolated_home: Path
) -> None:
    path = write_config(isolated_home, 1)
    batch = journal.create_journal([("PLsource", "Original"), ("PLsource", "Duplicate")])
    journal.update_task(
        batch, "PLsource", status=journal.TaskStatus.COMPLETED, target_playlist_id="PLexisting"
    )
    result = YtrixCLI(json_output=True).plists2mlists(path, resume=True)
    assert not youtube.calls
    assert result["summary"]["total"] == 1
    assert result["tasks"][0]["target_playlist_id"] == "PLexisting"
    assert journal.load_journal() is None


def test_stopped_batch_does_not_promise_automatic_retry(
    youtube: FakeYouTube, isolated_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_config(isolated_home, 1)
    youtube.errors[1] = make_http_error(429)
    YtrixCLI().plists2mlists(path)
    output = capsys.readouterr()
    assert "Use --resume" in output.out
    assert "automatically" not in output.err


@pytest.mark.parametrize("operation", ["create", "read"])
def test_rate_limit_retries_with_selected_client(
    youtube: FakeYouTube, isolated_home: Path, operation: str
) -> None:
    path = write_config(isolated_home, 2)
    if operation == "read":
        batch = journal.create_journal([("PLsource", "Source")])
        journal.update_task(batch, "PLsource", target_playlist_id="PLnew0")
        method = "get_playlist_videos"
        result = []
    else:
        method = "create_playlist_raw"
        result = "PLnew0"
    with patch(f"ytrix.api.{method}", side_effect=[make_http_error(429), result]) as request:
        YtrixCLI(json_output=True).plists2mlists(path, resume=operation == "read")
    assert [call.args[0] for call in request.call_args_list] == ["p0", "p1"]
    assert youtube.calls == [("p1", v.id) for v in SOURCE.videos]
    assert youtube.playlists == ALL_VIDEOS


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        (403, "insufficientPermissions"),
        (403, "playlistItemsNotAccessible"),
        (404, "playlistNotFound"),
        (404, "unknown"),
        (400, "badRequest"),
        (400, "invalidValue"),
        (400, "duplicate"),
    ],
)
def test_playlist_errors_stop_inserts_and_keep_task(
    youtube: FakeYouTube, isolated_home: Path, status: int, reason: str
) -> None:
    path = write_config(isolated_home, 1)
    youtube.errors = {i: make_http_error(status, reason) for i in range(1, 5)}
    result = YtrixCLI(json_output=True).plists2mlists(path)
    assert youtube.inserts == 1
    assert result["summary"]["failed"] == 1
    assert result["summary"]["videos_skipped"] == 0
    assert journal.load_journal().tasks[0].target_playlist_id == "PLnew0"


@pytest.mark.parametrize("reason", ["invalidValue", "duplicate"])
def test_video_id_specific_rejection_skips_only_that_video(
    youtube: FakeYouTube, isolated_home: Path, reason: str
) -> None:
    path = write_config(isolated_home, 1)
    error = make_http_error(400, reason)
    detail = {"reason": reason, "location": "snippet.resourceId.videoId"}
    error.content = json.dumps({"error": {"errors": [detail]}}).encode()
    youtube.errors[1] = error
    result = YtrixCLI(json_output=True).plists2mlists(path)
    assert result["tasks"][0]["skipped_video_ids"] == ["v0"]
    assert youtube.playlists == {"PLnew0": ["v1", "v2", "v3"]}


def test_resume_interrupted_matching(youtube: FakeYouTube, isolated_home: Path) -> None:
    path = write_config(isolated_home, 1)
    cli = YtrixCLI(json_output=True)
    with patch("ytrix.cli.batch.load_target_playlists_with_videos") as discover:
        discover.side_effect = [KeyboardInterrupt(), [SOURCE], [SOURCE]]
        with pytest.raises(KeyboardInterrupt):
            cli.plists2mlists(path)
        before = journal.get_journal_path().read_bytes()
        for preview in (True, False):
            result = cli.plists2mlists(path, resume=True, dry_run=preview)
            assert result["summary"]["skipped"] == 1
            if preview:
                assert journal.get_journal_path().read_bytes() == before
        assert discover.call_count == 3
    assert not youtube.calls
    assert journal.load_journal() is None


def test_resume_keeps_completed_no_match_decision(
    youtube: FakeYouTube, isolated_home: Path
) -> None:
    path = write_config(isolated_home, 1)
    cli = YtrixCLI(json_output=True)
    with (
        patch.object(cli, "_execute_batch", side_effect=KeyboardInterrupt()),
        pytest.raises(KeyboardInterrupt),
    ):
        cli.plists2mlists(path)
    assert journal.load_journal().tasks[0].match_type == "none"
    with patch("ytrix.cli.batch.load_target_playlists_with_videos") as discover:
        cli.plists2mlists(path, resume=True)
        discover.assert_not_called()
    assert youtube.playlists == ALL_VIDEOS


@pytest.mark.parametrize("visible", [True, False])
def test_uncertain_create_requires_explicit_retry(
    youtube: FakeYouTube, isolated_home: Path, visible: bool
) -> None:
    path = write_config(isolated_home, 2)

    def lost(*args: str) -> None:
        youtube.create(*args)
        raise TimeoutError("lost")

    with patch("ytrix.api.create_playlist_raw", side_effect=lost):
        YtrixCLI(json_output=True, project="p0").plists2mlists(path)
    cli = YtrixCLI(json_output=True, project="p1")
    owned = [Playlist("PLnew0", "Source" if visible else "Renamed")]
    with patch("ytrix.api.list_my_playlists", return_value=owned):
        result = cli.plists2mlists(path, resume=True)
        assert youtube.calls == [("p0", "create")]
        assert "--retry-uncertain" in result["tasks"][0]["error"]
        assert journal.load_journal().tasks[0].create_started
        cli.plists2mlists(path, resume=True, retry_uncertain=True)
    assert youtube.calls[1] == ("p1", "create")
    assert journal.load_journal() is None


@pytest.mark.parametrize("other", [True, False])
def test_initial_extraction_failure_retries_by_id(
    youtube: FakeYouTube, isolated_home: Path, other: bool
) -> None:
    path = write_config(isolated_home, 1)
    Path(path).write_text(
        "https://youtube.com/playlist?list=PLsource\n" + ("PLok" if other else "")
    )
    cli = YtrixCLI(json_output=True)
    with patch(
        "ytrix.extractor.extract_playlist",
        side_effect=[TimeoutError("timeout"), Playlist("PLok", "OK")],
    ):
        result = cli.plists2mlists(path)
    assert result["summary"]["failed"] == 1
    assert result["summary"]["completed"] == int(other)
    assert (cli._manager is not None) == other
    task = journal.load_journal().tasks[0]
    assert (task.source_playlist_id, task.status, task.error) == ("PLsource", "failed", "timeout")
    with patch("ytrix.cli.batch.load_target_playlists_with_videos", return_value=[SOURCE]):
        resumed = cli.plists2mlists(path, resume=True)
    assert resumed["summary"]["skipped"] == 1
    assert resumed["tasks"][0]["error"] is None
    assert journal.load_journal() is None


@pytest.mark.parametrize("json_output", [True, False])
@pytest.mark.parametrize("other", [True, False])
@pytest.mark.parametrize("line", ["bad!", "[/oops]"])
def test_invalid_line_reported(
    line: str,
    youtube: FakeYouTube,
    isolated_home: Path,
    capsys: pytest.CaptureFixture[str],
    json_output: bool,
    other: bool,
) -> None:
    path = write_config(isolated_home, 1)
    Path(path).write_text(line + "\n" + ("PLsource" if other else ""))
    result = YtrixCLI(json_output=json_output).plists2mlists(path)
    output = capsys.readouterr().out
    assert line in output
    if json_output:
        assert json.loads(output) == result
        assert line in (result["input_errors"][0] if other else result["error"])
    assert bool(youtube.calls) == other


@pytest.mark.parametrize(
    "errors",
    [
        None,
        {"reason": "videoNotFound"},
        [{"reason": "videoNotFound"}, {"reason": "playlistNotFound"}],
    ],
)
def test_malformed_or_mixed_api_errors_keep_task(
    youtube: FakeYouTube, isolated_home: Path, errors: object
) -> None:
    path = write_config(isolated_home, 1)
    error = make_http_error(404)
    error.content = json.dumps({"error": {"errors": errors}}).encode()
    youtube.errors[1] = error
    result = YtrixCLI(json_output=True).plists2mlists(path)
    assert result["summary"]["failed"] == 1
    assert journal.load_journal().tasks[0].target_playlist_id == "PLnew0"


def test_clear_reconciled_single_source(isolated_home: Path) -> None:
    path = write_config(isolated_home, 1)
    batch = journal.create_journal([("PLsource", "Source")])
    batch.tasks[0].create_started = True
    journal.save_journal(batch)
    Path(path).write_text("")
    cli = YtrixCLI(json_output=True)
    with pytest.raises(ValueError, match="No playlist URLs"):
        cli.plists2mlists(path)
    assert journal.load_journal() == batch
    assert cli.journal_status(clear=True) == {"cleared": True}
    assert journal.load_journal() is None
