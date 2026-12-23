"""Tests for copying CLI behaviour."""
# this_file: tests/test_cli_copying.py

import json
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from ytrix.__main__ import YtrixCLI
from ytrix.config import Config, get_config_dir
from ytrix.models import Playlist, Video
from ytrix.quota import record_quota

pytest_plugins = ["tests.cli_fixtures"]


class TestPlist2mlist:
    """Tests for plist2mlist command."""

    def test_copies_playlist(
        self, cli: YtrixCLI, mock_config: Config, mock_youtube_client: MagicMock
    ) -> None:
        """Copies playlist to user's channel."""
        source_playlist = Playlist(
            id="PLsource",
            title="Source Playlist",
            description="Description",
            videos=[
                Video(id="vid1", title="Video 1", channel="Ch", position=0),
                Video(id="vid2", title="Video 2", channel="Ch", position=1),
            ],
        )
        mock_youtube_client.playlists().insert().execute.return_value = {"id": "PLnew123"}

        with (
            patch("ytrix.cli.copying.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch("ytrix.cli.copying.extractor.extract_playlist", return_value=source_playlist),
            patch("ytrix.cli.copying.load_target_playlists_with_videos", return_value=[]),
            patch("ytrix.cli.copying.api.create_playlist", return_value="PLnew123"),
            patch("ytrix.cli.copying.api.add_video_to_playlist"),
        ):
            result = cli.plist2mlist("PLsource")

        assert "PLnew123" in result

    def test_dry_run_does_not_create(self, cli: YtrixCLI) -> None:
        """Dry run extracts but doesn't create playlist."""
        source_playlist = Playlist(
            id="PLsource",
            title="Source Playlist",
            description="Description",
            videos=[
                Video(id="vid1", title="Video 1", channel="Ch", position=0),
            ],
        )

        with (
            patch("ytrix.cli.copying.extractor.extract_playlist", return_value=source_playlist),
            patch("ytrix.cli.copying.api.create_playlist") as mock_create,
        ):
            result = cli.plist2mlist("PLsource", dry_run=True)

        mock_create.assert_not_called()
        assert result is None


class TestPlist2mlistFlags:
    """Tests for plist2mlist --title and --privacy flags."""

    def test_custom_title_dry_run(self, cli: YtrixCLI, capsys) -> None:
        """--title flag shows custom title in dry run."""
        source_playlist = Playlist(
            id="PLsource",
            title="Original Title",
            description="Desc",
            videos=[Video(id="v1", title="V1", channel="Ch", position=0)],
        )

        with patch("ytrix.cli.copying.extractor.extract_playlist", return_value=source_playlist):
            cli.plist2mlist("PLsource", dry_run=True, title="My Custom Title")

        captured = capsys.readouterr()
        assert "My Custom Title" in captured.out
        # The "Title:" line should show custom title, not original
        assert "Title: My Custom Title" in captured.out

    def test_custom_title_json_dry_run(self, cli_json: YtrixCLI, capsys) -> None:
        """--title flag with JSON output in dry run."""
        import json as json_mod

        source_playlist = Playlist(
            id="PLsource",
            title="Original Title",
            description="Desc",
            videos=[Video(id="v1", title="V1", channel="Ch", position=0)],
        )

        with patch("ytrix.cli.copying.extractor.extract_playlist", return_value=source_playlist):
            cli_json.plist2mlist("PLsource", dry_run=True, title="Custom Title")

        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["title"] == "Custom Title"

    def test_privacy_dry_run(self, cli: YtrixCLI, capsys) -> None:
        """--privacy flag shows in dry run."""
        source_playlist = Playlist(
            id="PLsource",
            title="Title",
            description="Desc",
            videos=[Video(id="v1", title="V1", channel="Ch", position=0)],
        )

        with patch("ytrix.cli.copying.extractor.extract_playlist", return_value=source_playlist):
            cli.plist2mlist("PLsource", dry_run=True, privacy="unlisted")

        captured = capsys.readouterr()
        assert "unlisted" in captured.out

    def test_privacy_json_dry_run(self, cli_json: YtrixCLI, capsys) -> None:
        """--privacy flag with JSON output in dry run."""
        import json as json_mod

        source_playlist = Playlist(
            id="PLsource",
            title="Title",
            description="Desc",
            videos=[Video(id="v1", title="V1", channel="Ch", position=0)],
        )

        with patch("ytrix.cli.copying.extractor.extract_playlist", return_value=source_playlist):
            cli_json.plist2mlist("PLsource", dry_run=True, privacy="private")

        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["privacy"] == "private"

    def test_invalid_privacy_raises(self, cli: YtrixCLI) -> None:
        """Invalid --privacy value raises ValueError."""
        with pytest.raises(ValueError, match="--privacy must be"):
            cli.plist2mlist("PLtest", privacy="invalid")

    def test_title_and_privacy_create(
        self, cli_json: YtrixCLI, mock_config: Config, mock_youtube_client: MagicMock, capsys
    ) -> None:
        """--title and --privacy are used when creating playlist."""
        import json as json_mod

        source_playlist = Playlist(
            id="PLsource",
            title="Original",
            description="Desc",
            videos=[Video(id="v1", title="V1", channel="Ch", position=0)],
        )

        with (
            patch("ytrix.cli.copying.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch("ytrix.cli.copying.extractor.extract_playlist", return_value=source_playlist),
            patch("ytrix.cli.copying.load_target_playlists_with_videos", return_value=[]),
            patch("ytrix.cli.copying.api.create_playlist", return_value="PLnew") as mock_create,
            patch("ytrix.cli.copying.api.add_video_to_playlist"),
        ):
            cli_json.plist2mlist("PLsource", title="Custom", privacy="unlisted")

        # Verify create_playlist was called with custom title and privacy
        mock_create.assert_called_once_with(mock_youtube_client, "Custom", "Desc", "unlisted")

        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["title"] == "Custom"
        assert parsed["privacy"] == "unlisted"


class TestPlists2mlistFlags:
    """Tests for plists2mlist --privacy flag."""

    def test_privacy_dry_run(self, cli: YtrixCLI, capsys, tmp_path: Path) -> None:
        """--privacy flag shows in dry run."""
        input_file = tmp_path / "playlists.txt"
        input_file.write_text("PLtest\n")

        playlist = Playlist(
            id="PLtest",
            title="Test",
            videos=[Video(id="v1", title="V1", channel="Ch", position=0)],
        )

        with patch("ytrix.cli.copying.extractor.extract_playlist", return_value=playlist):
            cli.plists2mlist(str(input_file), dry_run=True, privacy="unlisted")

        captured = capsys.readouterr()
        assert "Privacy: unlisted" in captured.out

    def test_privacy_json_dry_run(self, cli_json: YtrixCLI, capsys, tmp_path: Path) -> None:
        """--privacy flag with JSON output in dry run."""
        import json as json_mod

        input_file = tmp_path / "playlists.txt"
        input_file.write_text("PLtest\n")

        playlist = Playlist(
            id="PLtest",
            title="Test",
            videos=[Video(id="v1", title="V1", channel="Ch", position=0)],
        )

        with patch("ytrix.cli.copying.extractor.extract_playlist", return_value=playlist):
            cli_json.plists2mlist(str(input_file), dry_run=True, privacy="private")

        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["privacy"] == "private"

    def test_invalid_privacy_raises(self, cli: YtrixCLI, tmp_path: Path) -> None:
        """Invalid --privacy value raises ValueError."""
        input_file = tmp_path / "playlists.txt"
        input_file.write_text("PLtest\n")

        with pytest.raises(ValueError, match="--privacy must be"):
            cli.plists2mlist(str(input_file), privacy="invalid")

    def test_privacy_used_in_create(
        self,
        cli_json: YtrixCLI,
        mock_config: Config,
        mock_youtube_client: MagicMock,
        tmp_path: Path,
    ) -> None:
        """--privacy is passed to create_playlist."""
        input_file = tmp_path / "playlists.txt"
        input_file.write_text("PLtest\n")

        playlist = Playlist(
            id="PLtest",
            title="Test",
            videos=[Video(id="v1", title="V1", channel="Ch", position=0)],
        )

        with (
            patch("ytrix.cli.copying.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch("ytrix.cli.copying.extractor.extract_playlist", return_value=playlist),
            patch("ytrix.cli.copying.api.create_playlist", return_value="PLnew") as mock_create,
            patch("ytrix.cli.copying.api.add_video_to_playlist"),
        ):
            cli_json.plists2mlist(str(input_file), title="Merged", privacy="unlisted")

        # Verify create_playlist was called with privacy
        mock_create.assert_called_once()
        call_args = mock_create.call_args
        assert call_args.kwargs.get("privacy") == "unlisted"


class TestPlists2mlist:
    """Tests for plists2mlist command."""

    def test_merges_playlists_from_file(
        self, cli: YtrixCLI, mock_config: Config, mock_youtube_client: MagicMock, tmp_path: Path
    ) -> None:
        """Merges multiple playlists from file."""
        input_file = tmp_path / "playlists.txt"
        input_file.write_text("PLlist1\nPLlist2\n")

        playlist1 = Playlist(
            id="PLlist1",
            title="List 1",
            videos=[Video(id="v1", title="V1", channel="Ch", position=0)],
        )
        playlist2 = Playlist(
            id="PLlist2",
            title="List 2",
            videos=[Video(id="v2", title="V2", channel="Ch", position=0)],
        )

        with (
            patch("ytrix.cli.copying.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch(
                "ytrix.cli.copying.extractor.extract_playlist", side_effect=[playlist1, playlist2]
            ),
            patch("ytrix.cli.copying.api.create_playlist", return_value="PLmerged"),
            patch("ytrix.cli.copying.api.add_video_to_playlist"),
        ):
            result = cli.plists2mlist(str(input_file))

        assert result is not None
        assert "PLmerged" in result

    def test_deduplicates_videos(
        self,
        cli_json: YtrixCLI,
        mock_config: Config,
        mock_youtube_client: MagicMock,
        tmp_path: Path,
    ) -> None:
        """Skips duplicate videos when merging."""
        input_file = tmp_path / "playlists.txt"
        input_file.write_text("PLlist1\nPLlist2\n")

        # Both playlists have video "v1"
        playlist1 = Playlist(
            id="PLlist1",
            title="List 1",
            videos=[Video(id="v1", title="V1", channel="Ch", position=0)],
        )
        playlist2 = Playlist(
            id="PLlist2",
            title="List 2",
            videos=[
                Video(id="v1", title="V1", channel="Ch", position=0),  # duplicate
                Video(id="v2", title="V2", channel="Ch", position=1),
            ],
        )

        with (
            patch("ytrix.cli.copying.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch(
                "ytrix.cli.copying.extractor.extract_playlist", side_effect=[playlist1, playlist2]
            ),
            patch("ytrix.cli.copying.api.create_playlist", return_value="PLmerged"),
            patch("ytrix.cli.copying.api.add_video_to_playlist") as mock_add,
        ):
            result = cli_json.plists2mlist(str(input_file))

        # Should only add 2 unique videos, not 3
        assert mock_add.call_count == 2
        assert result is not None
        assert result["duplicates_skipped"] == 1


class TestPlist2mlists:
    """Tests for plist2mlists command."""

    def test_splits_by_channel(
        self, cli: YtrixCLI, mock_config: Config, mock_youtube_client: MagicMock
    ) -> None:
        """Splits playlist by channel."""
        source = Playlist(
            id="PLsource",
            title="Mixed",
            videos=[
                Video(id="v1", title="V1", channel="Channel A", position=0),
                Video(id="v2", title="V2", channel="Channel B", position=1),
            ],
        )

        with (
            patch("ytrix.cli.copying.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch("ytrix.cli.copying.extractor.extract_playlist", return_value=source),
            patch("ytrix.cli.copying.api.create_playlist", side_effect=["PL1", "PL2"]),
            patch("ytrix.cli.copying.api.add_video_to_playlist"),
        ):
            result = cli.plist2mlists("PLsource", by="channel")

        assert result is not None and len(result) == 2

    def test_splits_by_year(
        self, cli: YtrixCLI, mock_config: Config, mock_youtube_client: MagicMock
    ) -> None:
        """Splits playlist by year."""
        source = Playlist(
            id="PLsource",
            title="Mixed Years",
            videos=[
                Video(id="v1", title="V1", channel="Ch", position=0, upload_date="20230115"),
                Video(id="v2", title="V2", channel="Ch", position=1, upload_date="20240320"),
            ],
        )

        with (
            patch("ytrix.cli.copying.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch("ytrix.cli.copying.extractor.extract_playlist", return_value=source),
            patch("ytrix.cli.copying.api.create_playlist", side_effect=["PL2023", "PL2024"]),
            patch("ytrix.cli.copying.api.add_video_to_playlist"),
        ):
            result = cli.plist2mlists("PLsource", by="year")

        assert result is not None and len(result) == 2

    def test_json_output(
        self, cli_json: YtrixCLI, mock_config: Config, mock_youtube_client: MagicMock, capsys
    ) -> None:
        """JSON output returns structured data."""
        import json as json_mod

        source = Playlist(
            id="PLsource",
            title="Mixed",
            videos=[
                Video(id="v1", title="V1", channel="Channel A", position=0),
                Video(id="v2", title="V2", channel="Channel B", position=1),
            ],
        )

        with (
            patch("ytrix.cli.copying.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch("ytrix.cli.copying.extractor.extract_playlist", return_value=source),
            patch("ytrix.cli.copying.api.create_playlist", side_effect=["PL1", "PL2"]),
            patch("ytrix.cli.copying.api.add_video_to_playlist"),
        ):
            cli_json.plist2mlists("PLsource", by="channel")

        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["source_title"] == "Mixed"
        assert parsed["split_by"] == "channel"
        assert parsed["playlists_created"] == 2
        assert len(parsed["playlists"]) == 2

    def test_dry_run_shows_preview(self, cli: YtrixCLI, capsys) -> None:
        """Dry run shows what would be created without making changes."""
        source = Playlist(
            id="PLsource",
            title="Mixed",
            videos=[
                Video(id="v1", title="V1", channel="Channel A", position=0),
                Video(id="v2", title="V2", channel="Channel B", position=1),
            ],
        )

        with patch("ytrix.cli.copying.extractor.extract_playlist", return_value=source):
            result = cli.plist2mlists("PLsource", by="channel", dry_run=True)

        assert result is None  # No playlists created
        captured = capsys.readouterr()
        assert "Dry run" in captured.out
        assert "Channel A" in captured.out
        assert "Channel B" in captured.out

    def test_dry_run_json_output(self, cli_json: YtrixCLI, capsys) -> None:
        """Dry run with JSON returns planned playlists."""
        import json as json_mod

        source = Playlist(
            id="PLsource",
            title="Mixed",
            videos=[
                Video(id="v1", title="V1", channel="Channel A", position=0),
                Video(id="v2", title="V2", channel="Channel B", position=1),
            ],
        )

        with patch("ytrix.cli.copying.extractor.extract_playlist", return_value=source):
            cli_json.plist2mlists("PLsource", by="channel", dry_run=True)

        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["dry_run"] is True
        assert parsed["playlists_planned"] == 2
        assert len(parsed["playlists"]) == 2


class TestErrorCases:
    """Tests for error handling in CLI commands."""

    def test_extract_playlist_id_invalid_chars(self) -> None:
        """extract_playlist_id raises on invalid characters."""
        from ytrix.models import InvalidPlaylistError, extract_playlist_id

        with pytest.raises(InvalidPlaylistError, match="Invalid characters"):
            extract_playlist_id("PL@#$%invalid")

    def test_extract_playlist_id_empty(self) -> None:
        """extract_playlist_id raises on empty input."""
        from ytrix.models import InvalidPlaylistError, extract_playlist_id

        with pytest.raises(InvalidPlaylistError, match="Empty"):
            extract_playlist_id("")

    def test_extract_playlist_id_too_short(self) -> None:
        """extract_playlist_id raises on too-short input."""
        from ytrix.models import InvalidPlaylistError, extract_playlist_id

        with pytest.raises(InvalidPlaylistError, match="too short"):
            extract_playlist_id("P")

    def test_plist2mlists_invalid_by(self, cli: YtrixCLI) -> None:
        """plist2mlists raises on invalid --by value."""
        with pytest.raises(ValueError, match="--by must be"):
            cli.plist2mlists("PLtest", by="invalid")

    def test_plists2mlist_empty_file(self, cli: YtrixCLI, tmp_path: Path) -> None:
        """plists2mlist raises on empty file."""
        empty_file = tmp_path / "empty.txt"
        empty_file.write_text("")

        with pytest.raises(ValueError, match="No playlist URLs found"):
            cli.plists2mlist(str(empty_file))

    def test_plists2mlist_comments_only(self, cli: YtrixCLI, tmp_path: Path) -> None:
        """plists2mlist raises when file has only comments."""
        comments_file = tmp_path / "comments.txt"
        comments_file.write_text("# comment 1\n# comment 2\n")

        with pytest.raises(ValueError, match="No playlist URLs found"):
            cli.plists2mlist(str(comments_file))

    def test_ls_missing_config(self, cli: YtrixCLI) -> None:
        """ls raises when config file is missing."""
        with (
            patch(
                "ytrix.cli.listing.load_config", side_effect=FileNotFoundError("Config not found")
            ),
            pytest.raises(FileNotFoundError, match="Config not found"),
        ):
            cli.ls()


@pytest.fixture
def copy_source(mock_youtube_client: MagicMock) -> Iterator[MagicMock]:
    """Use real extraction, deduplication, config, quota accounting and API wrappers."""
    (get_config_dir() / "config.toml").write_text(
        "channel_id = 'UCtarget'\n[oauth]\nclient_id = 'client'\nclient_secret = 'secret'\n"
    )
    with (
        patch("ytrix.cli.copying.extractor.YoutubeDL") as ydl,
        patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
    ):
        yield ydl.return_value.__enter__.return_value.extract_info


@pytest.mark.parametrize("as_json", [True, False])
@pytest.mark.parametrize("existing", [6, 8])
def test_copy_matches_existing(
    as_json: bool, existing: int, copy_source: MagicMock, mock_youtube_client: MagicMock, capsys
) -> None:
    entries = [{"id": f"v{i}", "title": f"Track {i}"} for i in range(8)]
    copy_source.side_effect = [
        {"title": "Original", "entries": entries},
        {"entries": [{"id": "PLexisting", "title": "Existing"}]},
        {"entries": entries[:existing]},
    ]
    insert = mock_youtube_client.playlistItems().insert
    insert.return_value.execute.side_effect = [RuntimeError("unavailable"), {"id": "item7"}]
    mock_youtube_client.reset_mock()

    result = YtrixCLI(json_output=as_json, throttle=0).plist2mlist("PLoriginal")
    out = capsys.readouterr().out
    url = "https://www.youtube.com/playlist?list=PLexisting"
    mock_youtube_client.playlists().insert.assert_not_called()
    if as_json:
        assert json.loads(out) == result
        assert result["url"] == url
    else:
        assert result == url
        assert url in out

    if existing == 8:
        insert.assert_not_called()
        if as_json:
            assert result["action"] == "skipped"
            assert result["reason"] == "exact_match"
        else:
            assert "Exact match found: Existing" in out
        return

    snippets = [call.kwargs["body"]["snippet"] for call in insert.call_args_list]
    assert [(s["playlistId"], s["resourceId"]["videoId"]) for s in snippets] == [
        ("PLexisting", "v6"),
        ("PLexisting", "v7"),
    ]
    if as_json:
        assert result["action"] == "updated"
        assert result["videos_added"] == 1
        assert result["videos_skipped"] == [{"id": "v6", "error": "unavailable"}]
    else:
        assert "Partial match (75%): Existing" in out
        assert "Skipped v6: unavailable" in out
        assert "Updated:" in out


@pytest.mark.parametrize("as_json", [False, True])
def test_copy_exhausted_quota(
    as_json: bool, copy_source: MagicMock, mock_youtube_client: MagicMock, capsys
) -> None:
    copy_source.return_value = {"entries": [{"id": "v1"}]}
    record_quota("playlists.insert", units=10000)
    mock_youtube_client.reset_mock()
    with pytest.raises(ValueError, match="only 0 available"):
        YtrixCLI(json_output=as_json).plist2mlist("PLsource", dedup=False)
    assert not mock_youtube_client.mock_calls
    assert ("Shortage:" in capsys.readouterr().out) is not as_json


def test_preview_shows_only_first_five(copy_source: MagicMock, capsys) -> None:
    copy_source.return_value = {
        "entries": [{"id": f"v{i}", "title": f"Track {i}"} for i in range(7)]
    }
    YtrixCLI().plist2mlist("PLsource", dry_run=True)
    out = capsys.readouterr().out
    assert "Track 4" in out and "Track 5" not in out
    assert "... and 2 more" in out


@pytest.mark.parametrize("as_json", [False, True])
def test_merge_failure_and_duplicates(
    as_json: bool, tmp_path: Path, copy_source: MagicMock, mock_ytdlp_playlist_info: dict, capsys
) -> None:
    path = tmp_path / "sources.txt"
    path.write_text("PLfirst\nPLbad\nPLlast\n")
    copy_source.side_effect = [
        mock_ytdlp_playlist_info,
        RuntimeError("private"),
        mock_ytdlp_playlist_info,
    ]
    result = YtrixCLI(json_output=as_json).plists2mlist(str(path), dry_run=True)
    out = capsys.readouterr().out
    if as_json:
        assert json.loads(out) == result
        assert result["unique_videos"] == result["duplicates_skipped"] == 2
        assert len(result["source_playlists"]) == 2
    else:
        assert "Skipped PLbad: private" in out
        assert "Duplicates skipped: 2" in out
        assert "Unique videos: 2" in out


def test_merge_without_videos(tmp_path: Path, copy_source: MagicMock) -> None:
    path = tmp_path / "sources.txt"
    path.write_text("PLempty")
    copy_source.return_value = {"entries": []}
    with pytest.raises(ValueError, match="No videos found"):
        YtrixCLI().plists2mlist(str(path))
    copy_source.assert_called_once_with(
        "https://www.youtube.com/playlist?list=PLempty", download=False
    )
