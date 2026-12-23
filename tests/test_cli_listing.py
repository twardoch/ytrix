"""Tests for listing CLI behaviour."""
# this_file: tests/test_cli_listing.py

import json
from unittest.mock import MagicMock, patch

import pytest

from ytrix.__main__ import YtrixCLI, main
from ytrix.config import Config
from ytrix.models import Playlist, Video

pytest_plugins = ["tests.cli_fixtures"]


class TestList:
    """Tests for list command."""

    def test_list_playlists(
        self, cli: YtrixCLI, mock_config: Config, mock_youtube_client: MagicMock, capsys
    ) -> None:
        """List command shows playlists."""
        playlists = [
            Playlist(id="PL1", title="Playlist 1"),
            Playlist(id="PL2", title="Playlist 2", privacy="unlisted"),
        ]

        with (
            patch("ytrix.cli.listing.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch("ytrix.cli.listing.api.list_my_playlists", return_value=playlists),
        ):
            cli.ls()

        captured = capsys.readouterr()
        assert "Playlist 1" in captured.out
        assert "Playlist 2" in captured.out
        assert "[unlisted]" in captured.out

    def test_list_json_output(
        self, cli_json: YtrixCLI, mock_config: Config, mock_youtube_client: MagicMock, capsys
    ) -> None:
        """List with JSON output returns dict."""
        import json as json_mod

        playlists = [
            Playlist(id="PL1", title="Playlist 1"),
        ]

        with (
            patch("ytrix.cli.listing.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch("ytrix.cli.listing.api.list_my_playlists", return_value=playlists),
        ):
            cli_json.ls()

        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["count"] == 1
        assert parsed["playlists"][0]["id"] == "PL1"

    def test_list_empty_shows_message(
        self, cli: YtrixCLI, mock_config: Config, mock_youtube_client: MagicMock, capsys
    ) -> None:
        """List command shows message when no playlists."""
        with (
            patch("ytrix.cli.listing.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch("ytrix.cli.listing.api.list_my_playlists", return_value=[]),
        ):
            cli.ls()

        captured = capsys.readouterr()
        assert "No playlists found" in captured.out

    def test_list_empty_json_output(
        self, cli_json: YtrixCLI, mock_config: Config, mock_youtube_client: MagicMock, capsys
    ) -> None:
        """List with JSON output returns empty list when no playlists."""
        import json as json_mod

        with (
            patch("ytrix.cli.listing.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch("ytrix.cli.listing.api.list_my_playlists", return_value=[]),
        ):
            cli_json.ls()

        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["count"] == 0
        assert parsed["playlists"] == []

    def test_list_with_count(
        self, cli: YtrixCLI, mock_config: Config, mock_youtube_client: MagicMock, capsys
    ) -> None:
        """List with --count shows video counts."""
        playlists = [Playlist(id="PL1", title="Playlist 1")]
        videos = [Video(id="v1", title="V1", channel="Ch", position=0)]

        with (
            patch("ytrix.cli.listing.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch("ytrix.cli.listing.api.list_my_playlists", return_value=playlists),
            patch(
                "ytrix.cli.listing.extractor.get_video_count", side_effect=RuntimeError("private")
            ),
            patch("ytrix.cli.listing.api.get_playlist_videos", return_value=videos),
        ):
            cli.ls(count=True)

        captured = capsys.readouterr()
        assert "1 videos" in captured.out

    def test_list_with_count_json(
        self, cli_json: YtrixCLI, mock_config: Config, mock_youtube_client: MagicMock, capsys
    ) -> None:
        """List with --count and JSON includes video_count."""
        import json as json_mod

        playlists = [Playlist(id="PL1", title="Playlist 1")]
        videos = [
            Video(id="v1", title="V1", channel="Ch", position=0),
            Video(id="v2", title="V2", channel="Ch", position=1),
        ]

        with (
            patch("ytrix.cli.listing.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch("ytrix.cli.listing.api.list_my_playlists", return_value=playlists),
            patch(
                "ytrix.cli.listing.extractor.get_video_count", side_effect=RuntimeError("private")
            ),
            patch("ytrix.cli.listing.api.get_playlist_videos", return_value=videos),
        ):
            cli_json.ls(count=True)

        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["playlists"][0]["video_count"] == 2

    def test_list_user_playlists(self, cli: YtrixCLI, capsys) -> None:
        """List playlists from another user via yt-dlp."""
        playlists = [
            Playlist(id="PLuser1", title="User Playlist 1"),
            Playlist(id="PLuser2", title="User Playlist 2"),
        ]

        with patch("ytrix.cli.listing.extractor.extract_channel_playlists", return_value=playlists):
            cli.ls(user="@testchannel")

        captured = capsys.readouterr()
        assert "User Playlist 1" in captured.out
        assert "User Playlist 2" in captured.out
        assert "PLuser1" in captured.out

    def test_list_user_empty(self, cli: YtrixCLI, capsys) -> None:
        """List --user shows message when no playlists found."""
        with patch("ytrix.cli.listing.extractor.extract_channel_playlists", return_value=[]):
            cli.ls(user="@emptychannel")

        captured = capsys.readouterr()
        assert "No playlists found" in captured.out

    def test_list_user_json_output(self, cli_json: YtrixCLI, capsys) -> None:
        """List --user with JSON output returns dict."""
        import json as json_mod

        playlists = [Playlist(id="PLuser1", title="User Playlist 1")]

        with patch("ytrix.cli.listing.extractor.extract_channel_playlists", return_value=playlists):
            cli_json.ls(user="@testchannel")

        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["count"] == 1
        assert parsed["playlists"][0]["id"] == "PLuser1"

    def test_list_urls_json(self, monkeypatch, capsys) -> None:
        monkeypatch.setattr("sys.argv", ["ytrix", "--json-output", "ls", "--user=@test", "--urls"])
        playlists = [Playlist(id="PL1", title="Playlist 1")]
        with patch("ytrix.cli.listing.extractor.extract_channel_playlists", return_value=playlists):
            main()

        assert json.loads(capsys.readouterr().out) == {
            "count": 1,
            "playlists": [{"url": "https://youtube.com/playlist?list=PL1"}],
        }

    def test_list_urls_output(
        self, cli: YtrixCLI, mock_config: Config, mock_youtube_client: MagicMock, capsys
    ) -> None:
        """List --urls outputs only URLs, one per line."""
        playlists = [
            Playlist(id="PL1", title="Playlist 1"),
            Playlist(id="PL2", title="Playlist 2"),
        ]

        with (
            patch("ytrix.cli.listing.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch("ytrix.cli.listing.api.list_my_playlists", return_value=playlists),
        ):
            result = cli.ls(urls=True)

        assert result is None
        captured = capsys.readouterr()
        lines = captured.out.strip().split("\n")
        assert len(lines) == 2
        assert "https://youtube.com/playlist?list=PL1" in lines[0]
        assert "https://youtube.com/playlist?list=PL2" in lines[1]
        # Should not have Rich formatting
        assert "[" not in captured.out or "list=" in captured.out

    def test_list_user_urls_output(self, cli: YtrixCLI, capsys) -> None:
        """List --user --urls outputs only URLs from another user's channel."""
        playlists = [
            Playlist(id="PLuser1", title="User Playlist 1"),
            Playlist(id="PLuser2", title="User Playlist 2"),
        ]

        with patch("ytrix.cli.listing.extractor.extract_channel_playlists", return_value=playlists):
            result = cli.ls(user="@testchannel", urls=True)

        assert result is None
        captured = capsys.readouterr()
        lines = captured.out.strip().split("\n")
        assert len(lines) == 2
        assert "https://youtube.com/playlist?list=PLuser1" in lines[0]
        assert "https://youtube.com/playlist?list=PLuser2" in lines[1]


class TestListUserWithCount:
    """Tests for ls --user --count flag."""

    def test_list_user_with_count(self, cli: YtrixCLI, capsys) -> None:
        """List --user --count shows video counts via yt-dlp."""
        playlists = [
            Playlist(id="PLuser1", title="User Playlist 1"),
            Playlist(id="PLuser2", title="User Playlist 2"),
        ]

        with (
            patch("ytrix.cli.listing.extractor.extract_channel_playlists", return_value=playlists),
            patch("ytrix.cli.listing.extractor.get_video_count", side_effect=[10, 25]),
        ):
            cli.ls(user="@testchannel", count=True)

        captured = capsys.readouterr()
        assert "10 videos" in captured.out
        assert "25 videos" in captured.out

    def test_list_user_with_count_json(self, cli_json: YtrixCLI, capsys) -> None:
        """List --user --count with JSON includes video_count."""
        import json as json_mod

        playlists = [
            Playlist(id="PLuser1", title="User Playlist 1"),
        ]

        with (
            patch("ytrix.cli.listing.extractor.extract_channel_playlists", return_value=playlists),
            patch("ytrix.cli.listing.extractor.get_video_count", return_value=42),
        ):
            cli_json.ls(user="@testchannel", count=True)

        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["playlists"][0]["video_count"] == 42


@pytest.mark.parametrize("json_output", [False, True])
def test_public_channel_count_failure_propagates(json_output, capsys):
    with patch("ytrix.extractor.YoutubeDL") as ydl:
        extract = ydl.return_value.__enter__.return_value.extract_info
        extract.side_effect = [
            {"entries": [{"id": "PL123", "title": "Public"}]},
            RuntimeError("unavailable"),
        ]
        with pytest.raises(RuntimeError, match="unavailable"):
            YtrixCLI(json_output=json_output).ls(user="@test", count=True)
    assert "PL123" in extract.call_args.args[0]
    output = capsys.readouterr().out
    assert output == "" if json_output else "Fetching video counts" in output
