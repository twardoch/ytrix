"""Transcript commands through the yt-dlp boundary."""
# this_file: tests/test_cli_transcripts.py

import json
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yaml

from ytrix import info
from ytrix.__main__ import YtrixCLI


@pytest.fixture
def downloads(mock_ytdlp_playlist_info, mock_ytdlp_info):
    def extract(url, download):
        if "PLbroken" in url:
            raise RuntimeError("private playlist")
        if "list=" in url:
            return mock_ytdlp_playlist_info
        if "vid2" in url:
            return {}
        return mock_ytdlp_info

    def save(opts, urls):
        if "subtitleslangs" in opts:
            lang = opts["subtitleslangs"][0]
            if lang == "en":
                path = Path(opts["outtmpl"]).parent / "vid1.en-orig.srt"
                path.write_text("1\n00:00:00,000 --> 00:00:02,000\nHello there!")
        elif "vid2" in urls[0]:
            raise RuntimeError("video removed")
        else:
            Path(opts["outtmpl"] % {"ext": "mp4"}).write_bytes(b"movie")

    @contextmanager
    def open_client(opts):
        client = MagicMock()
        client.extract_info.side_effect = extract
        client.download.side_effect = lambda urls: save(opts, urls)
        yield client

    with (
        patch("ytrix.info.YoutubeDL", side_effect=open_client) as factory,
        patch("ytrix.info.time.sleep"),
    ):
        yield factory


@pytest.mark.parametrize("as_json", [True, False])
@pytest.mark.parametrize("video,langs", [(True, " EN,fr"), (False, ("en",))])
def test_plist2info(tmp_path, capsys, downloads, as_json, video, langs):
    cli = YtrixCLI(json_output=as_json)
    folder = tmp_path / "Test Playlist"
    result = cli.plist2info("PLtest123", str(tmp_path), langs=langs, video=video)
    stdout = capsys.readouterr().out
    if as_json:
        expected = dict(
            playlist_id="PLtest123", title=folder.name, video_count=2, output_folder=str(folder)
        )
        if video:
            expected.update(videos_downloaded=1, videos_failed=1)
        assert json.loads(stdout) == result == expected
    else:
        assert result == str(folder)
        assert "Video 1" in stdout and "2 videos processed" in stdout
        assert ("1 videos downloaded, 1 failed" in stdout) == video
    assert (folder / "001_Video 1.mp4").exists() == video
    assert (folder / "001_Video 1.en.md").read_text().endswith("Hello there!\n")
    assert [
        v["id"] for v in yaml.safe_load((folder / "playlist.yaml").read_text())["videos"].values()
    ] == [
        "vid1",
        "vid2",
    ]
    assert [
        c.args[0]["subtitleslangs"]
        for c in downloads.call_args_list
        if "subtitleslangs" in c.args[0]
    ] == [["en"]]


@pytest.mark.parametrize("as_json", [True, False])
@pytest.mark.parametrize("parallel", [True, False])
@pytest.mark.parametrize("video", [True, False])
def test_plists2info_partial_success(
    tmp_path, monkeypatch, capsys, downloads, as_json, parallel, video
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(info, "MAX_PARALLEL_WORKERS", 2)
    Path("lists").write_text("# playlists\nPLtest123\nPLbroken\n")
    result = YtrixCLI(json_output=as_json).plists2info("lists", parallel=parallel, video=video)
    stdout = capsys.readouterr().out
    folder = Path.cwd() / "Test Playlist"
    assert (folder / "001_Video 1.en.srt").exists()
    assert not (folder / "001_Video 1.de.md").exists()
    if as_json:
        assert json.loads(stdout) == result
        assert result["playlists_processed"] == 2
        failure, success = sorted(result["playlists"], key=lambda item: item["success"])
        assert failure == {"url": "PLbroken", "error": "private playlist", "success": False}
        assert success["output_folder"] == str(folder)
        if video:
            assert (result["videos_downloaded"], result["videos_failed"]) == (1, 1)
        else:
            assert "videos_downloaded" not in result
    else:
        assert result == [str(folder)]
        assert "private playlist" in stdout and "Processed 1/2 playlists" in stdout
        assert ("Videos: 1 downloaded, 1 failed" in stdout) == video
        assert ("parallel (2 workers)" in stdout) == parallel


def test_plist2info_language_limit_and_resume(tmp_path, downloads):
    cli = YtrixCLI(json_output=True)
    for _ in range(2):
        cli.plist2info("PLtest123", str(tmp_path), max_languages=1)
    assert sum("subtitleslangs" in c.args[0] for c in downloads.call_args_list) == 1
    assert (tmp_path / "Test Playlist" / "001_Video 1.en.srt").exists()
