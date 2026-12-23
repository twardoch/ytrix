"""End-to-end tests of interrupted batch copies against a fake YouTube service."""
# this_file: tests/test_batch_resume.py

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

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
        self.inserts = 0
        self.errors: dict[int, BaseException] = {}

    def create(self, _client: Any, title: str, *_args: Any) -> str:
        playlist_id = f"PLnew{len(self.playlists)}"
        self.playlists[playlist_id] = []
        return playlist_id

    def add(self, _client: Any, playlist_id: str, video_id: str) -> str:
        self.inserts += 1
        if error := self.errors.pop(self.inserts, None):
            raise error
        self.playlists[playlist_id].append(video_id)
        return "item"

    def videos(self, _client: Any, playlist_id: str) -> list[Video]:
        return [Video(id=v, title=v, channel="", position=0) for v in self.playlists[playlist_id]]


@pytest.fixture
def youtube(monkeypatch: pytest.MonkeyPatch) -> FakeYouTube:
    fake = FakeYouTube()
    monkeypatch.setattr("ytrix.api.create_playlist_raw", fake.create)
    monkeypatch.setattr("ytrix.api.add_video_to_playlist_raw", fake.add)
    monkeypatch.setattr("ytrix.api.get_playlist_videos", fake.videos)
    monkeypatch.setattr("ytrix.api.get_youtube_client", lambda _config: object())
    monkeypatch.setattr("ytrix.projects.ProjectManager.get_client", lambda _self: object())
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


def test_batch_stops_when_every_project_is_exhausted(youtube, isolated_home, capsys):
    path = write_config(isolated_home, 2)
    youtube.errors = {n: make_http_error(403, "quotaExceeded") for n in range(3, 20)}

    YtrixCLI(json_output=True).plists2mlists(path)

    assert youtube.playlists == {"PLnew0": ["v0", "v1"]}
    assert json.loads(capsys.readouterr().out)["summary"]["failed"] == 1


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
        patch.setattr("ytrix.projects.ProjectManager.get_client", lambda _self: object())
        cli._get_youtube_client(load_config())
    quota.record_quota("playlists.insert")
    quota.record_quota("playlistItems.list")

    projects.reset_project_manager()  # a new process reads the state back from disk
    cli.projects()
    used = {p["name"]: p["quota_used"] for p in json.loads(capsys.readouterr().out)["projects"]}
    assert used == {"p0": 0, "p1": 51}


def test_dry_run_keeps_the_journal_of_an_interrupted_batch(youtube, isolated_home):
    path = write_config(isolated_home, 1)
    youtube.errors[3] = make_http_error(403, "quotaExceeded")
    YtrixCLI(json_output=True).plists2mlists(path)
    before = journal.get_journal_path().read_text()

    YtrixCLI(json_output=True).plists2mlists(path, dry_run=True)
    assert journal.get_journal_path().read_text() == before

    YtrixCLI(json_output=True).plists2mlists(path, resume=True)
    assert youtube.playlists == ALL_VIDEOS
