"""Tests for yaml_sync CLI behaviour."""
# this_file: tests/test_cli_yaml_sync.py

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yaml

from ytrix.__main__ import YtrixCLI
from ytrix.config import Config, get_config_dir
from ytrix.models import Playlist, Video

pytest_plugins = ["tests.cli_fixtures"]


class TestMlists2yaml:
    """Tests for mlists2yaml command."""

    def test_exports_playlists(
        self, cli: YtrixCLI, mock_config: Config, mock_youtube_client: MagicMock, tmp_path: Path
    ) -> None:
        """Exports all playlists to YAML."""
        playlists = [
            Playlist(id="PL1", title="Playlist 1"),
            Playlist(id="PL2", title="Playlist 2"),
        ]
        output_path = tmp_path / "playlists.yaml"

        with (
            patch("ytrix.cli.yaml_sync.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch("ytrix.cli.yaml_sync.api.list_my_playlists", return_value=playlists),
        ):
            result = cli.mlists2yaml(str(output_path), details=False)

        assert result == str(output_path)
        assert output_path.exists()
        content = output_path.read_text()
        assert "PL1" in content
        assert "PL2" in content

    def test_json_output_returns_dict(
        self, cli_json: YtrixCLI, mock_config: Config, mock_youtube_client: MagicMock, capsys
    ) -> None:
        """JSON output returns dict and prints JSON."""
        import json as json_mod

        playlists = [
            Playlist(id="PL1", title="Playlist 1"),
            Playlist(id="PL2", title="Playlist 2"),
        ]

        with (
            patch("ytrix.cli.yaml_sync.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch("ytrix.cli.yaml_sync.api.list_my_playlists", return_value=playlists),
        ):
            result = cli_json.mlists2yaml(details=False)

        assert isinstance(result, dict)
        assert result["count"] == 2
        assert len(result["playlists"]) == 2

        # Verify JSON was printed
        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["count"] == 2


class TestYaml2mlists:
    """Tests for yaml2mlists command."""

    def test_applies_changes_dry_run(
        self, cli: YtrixCLI, mock_config: Config, mock_youtube_client: MagicMock, tmp_path: Path
    ) -> None:
        """Dry run shows changes without applying."""
        yaml_file = tmp_path / "playlists.yaml"
        yaml_file.write_text(
            """
playlists:
  - id: PL123
    title: New Title
    description: New Desc
    privacy: public
"""
        )

        current = Playlist(id="PL123", title="Old Title", description="Old Desc")
        mock_youtube_client.playlists().list().execute.return_value = {
            "items": [
                {
                    "id": "PL123",
                    "snippet": {"title": "Old Title", "description": "Old Desc"},
                    "status": {"privacyStatus": "public"},
                }
            ]
        }
        mock_youtube_client.playlistItems().list().execute.return_value = {"items": []}

        with (
            patch("ytrix.cli.yaml_sync.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch("ytrix.cli.yaml_sync.api.get_playlist_with_videos", return_value=current),
            patch("ytrix.cli.yaml_sync.api.update_playlist") as mock_update,
        ):
            cli.yaml2mlists(str(yaml_file), dry_run=True)

        mock_update.assert_not_called()

    def test_json_output(
        self,
        cli_json: YtrixCLI,
        mock_config: Config,
        mock_youtube_client: MagicMock,
        tmp_path: Path,
        capsys,
    ) -> None:
        """JSON output returns structured diff data."""
        import json as json_mod

        yaml_file = tmp_path / "playlists.yaml"
        yaml_file.write_text(
            """
playlists:
  - id: PL123
    title: New Title
    description: Desc
    privacy: public
"""
        )

        current = Playlist(id="PL123", title="Old Title", description="Desc")

        with (
            patch("ytrix.cli.yaml_sync.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch("ytrix.cli.yaml_sync.api.get_playlist_with_videos", return_value=current),
        ):
            cli_json.yaml2mlists(str(yaml_file), dry_run=True)

        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["dry_run"] is True
        assert parsed["playlists_processed"] == 1
        assert parsed["playlists"][0]["playlist_id"] == "PL123"
        assert "title" in parsed["playlists"][0]["changes"]


class TestMlist2yaml:
    """Tests for mlist2yaml command."""

    def test_exports_single_playlist(
        self, cli: YtrixCLI, mock_config: Config, mock_youtube_client: MagicMock, tmp_path: Path
    ) -> None:
        """Exports single playlist to YAML using yt-dlp for videos."""
        videos = [Video(id="v1", title="V1", channel="Ch", position=0)]
        extracted_playlist = Playlist(
            id="PLsingle",
            title="Single Playlist",
            videos=videos,
        )
        output_path = tmp_path / "single.yaml"

        # Mock the API metadata response
        mock_youtube_client.playlists.return_value.list.return_value.execute.return_value = {
            "items": [
                {
                    "snippet": {"title": "Single Playlist", "description": "Test desc"},
                    "status": {"privacyStatus": "public"},
                }
            ]
        }

        with (
            patch("ytrix.cli.yaml_sync.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch(
                "ytrix.cli.yaml_sync.extractor.extract_playlist", return_value=extracted_playlist
            ),
        ):
            result = cli.mlist2yaml("PLsingle", output=str(output_path))

        assert result == str(output_path)
        assert output_path.exists()
        assert "PLsingle" in output_path.read_text()

    def test_json_output(
        self, cli_json: YtrixCLI, mock_config: Config, mock_youtube_client: MagicMock, capsys
    ) -> None:
        """JSON output returns playlist data."""
        import json as json_mod

        videos = [Video(id="v1", title="V1", channel="Ch", position=0)]
        extracted_playlist = Playlist(
            id="PLsingle",
            title="Single Playlist",
            videos=videos,
        )

        # Mock the API metadata response
        mock_youtube_client.playlists.return_value.list.return_value.execute.return_value = {
            "items": [
                {
                    "snippet": {"title": "Single Playlist", "description": ""},
                    "status": {"privacyStatus": "public"},
                }
            ]
        }

        with (
            patch("ytrix.cli.yaml_sync.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch(
                "ytrix.cli.yaml_sync.extractor.extract_playlist", return_value=extracted_playlist
            ),
        ):
            cli_json.mlist2yaml("PLsingle")

        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["playlist"]["id"] == "PLsingle"
        assert parsed["playlist"]["title"] == "Single Playlist"
        assert len(parsed["playlist"]["videos"]) == 1

    def test_falls_back_to_api_for_private_playlist(
        self, cli: YtrixCLI, mock_config: Config, mock_youtube_client: MagicMock, tmp_path: Path
    ) -> None:
        """Falls back to API when yt-dlp fails (e.g., private playlist)."""
        videos = [Video(id="v1", title="V1", channel="Ch", position=0)]
        output_path = tmp_path / "private.yaml"

        # Mock the API metadata response
        mock_youtube_client.playlists.return_value.list.return_value.execute.return_value = {
            "items": [
                {
                    "snippet": {"title": "Private Playlist", "description": ""},
                    "status": {"privacyStatus": "private"},
                }
            ]
        }

        with (
            patch("ytrix.cli.yaml_sync.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch(
                "ytrix.cli.yaml_sync.extractor.extract_playlist", side_effect=Exception("Private")
            ),
            patch("ytrix.cli.yaml_sync.api.get_playlist_videos", return_value=videos),
        ):
            result = cli.mlist2yaml("PLprivate", output=str(output_path))

        assert result == str(output_path)
        assert output_path.exists()
        content = output_path.read_text()
        assert "PLprivate" in content
        assert "private" in content


class TestYaml2mlist:
    """Tests for yaml2mlist command."""

    def test_delegates_to_yaml2mlists(
        self, cli: YtrixCLI, mock_config: Config, mock_youtube_client: MagicMock, tmp_path: Path
    ) -> None:
        """Delegates to yaml2mlists for single playlist."""
        yaml_file = tmp_path / "playlist.yaml"
        yaml_file.write_text(
            """
playlists:
  - id: PL123
    title: Test
    description: Desc
    privacy: public
"""
        )

        current = Playlist(id="PL123", title="Test", description="Desc")

        with (
            patch("ytrix.cli.yaml_sync.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch("ytrix.cli.yaml_sync.api.get_playlist_with_videos", return_value=current),
        ):
            # Should not raise
            cli.yaml2mlist(str(yaml_file), dry_run=True)

    def test_json_output_returns_result(
        self,
        cli_json: YtrixCLI,
        mock_config: Config,
        mock_youtube_client: MagicMock,
        tmp_path: Path,
        capsys,
    ) -> None:
        """JSON output returns structured data."""
        import json as json_mod

        yaml_file = tmp_path / "playlist.yaml"
        yaml_file.write_text(
            """
playlists:
  - id: PL123
    title: Updated Title
    description: Desc
    privacy: public
"""
        )

        current = Playlist(id="PL123", title="Original", description="Desc")

        with (
            patch("ytrix.cli.yaml_sync.load_config", return_value=mock_config),
            patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client),
            patch("ytrix.cli.yaml_sync.api.get_playlist_with_videos", return_value=current),
            patch("ytrix.cli.yaml_sync.api.update_playlist"),
        ):
            result = cli_json.yaml2mlist(str(yaml_file))

        assert result is not None
        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert "playlists_processed" in parsed
        assert parsed["playlists_processed"] == 1


@pytest.fixture
def youtube(mock_youtube_client, sample_playlist_data):
    (get_config_dir() / "config.toml").write_text(
        "channel_id = 'UC123'\n[oauth]\nclient_id = 'id'\nclient_secret = 'secret'"
    )
    mock_youtube_client.playlists().list().execute.return_value = {"items": [sample_playlist_data]}
    with patch("ytrix.cli.base.api.get_youtube_client", return_value=mock_youtube_client):
        yield mock_youtube_client


def _items(*ids: str) -> dict:
    return {
        "items": [{"id": f"item-{vid}", "snippet": {"resourceId": {"videoId": vid}}} for vid in ids]
    }


@pytest.mark.parametrize("as_json", [True, False])
def test_export_details_uses_api_only_for_private_playlist(
    youtube, sample_playlist_data, mock_ytdlp_playlist_info, as_json, tmp_path, capsys
) -> None:
    private = dict(sample_playlist_data, id="PLprivate", status={"privacyStatus": "private"})
    youtube.playlists().list().execute.return_value = {"items": [sample_playlist_data, private]}
    items = youtube.playlistItems()
    items.list().execute.return_value = _items("private1")
    items.reset_mock()
    path = tmp_path / "all.yaml"
    with patch("ytrix.extractor.YoutubeDL") as downloader:
        downloader.return_value.__enter__.return_value.extract_info.side_effect = [
            mock_ytdlp_playlist_info,
            RuntimeError("private"),
        ]
        result = YtrixCLI(json_output=as_json).mlists2yaml(str(path), details=True)
    items.list.assert_called_once()
    assert items.list.call_args.kwargs["playlistId"] == "PLprivate"
    if as_json:
        assert not path.exists()
        assert json.loads(capsys.readouterr().out) == result
        data = result
    else:
        assert result == str(path)
        assert "Found 2 playlists" in capsys.readouterr().out
        data = yaml.safe_load(path.read_text())
    assert [[v["id"] for v in p["videos"]] for p in data["playlists"]] == [
        ["vid1", "vid2"],
        ["private1"],
    ]


def test_export_single_playlist_as_json(youtube, mock_ytdlp_playlist_info, capsys) -> None:
    with patch("ytrix.extractor.YoutubeDL") as downloader:
        downloader.return_value.__enter__.return_value.extract_info.return_value = (
            mock_ytdlp_playlist_info
        )
        result = YtrixCLI(json_output=True).mlist2yaml("PL123abc")
    assert json.loads(capsys.readouterr().out) == result
    assert result["playlist"]["title"] == "Sample Playlist"
    assert result["playlist"]["videos"][1]["id"] == "vid2"


@pytest.mark.parametrize("as_json", [False, True])
def test_import_missing_playlist_continues_to_unchanged_entry(
    youtube, sample_playlist_data, tmp_path, capsys, as_json
) -> None:
    path = tmp_path / "edits.yaml"
    path.write_text("""playlists:
- id: PLmissing
  title: Gone
- id: PL123abc
  title: Sample Playlist
  description: A sample playlist for testing
""")
    youtube.playlists().list().execute.side_effect = [
        {"items": []},
        {"items": [sample_playlist_data]},
    ]
    result = YtrixCLI(json_output=as_json).yaml2mlists(str(path))
    out = capsys.readouterr().out
    if as_json:
        assert json.loads(out) == result
        assert result["playlists_processed"] == 2
        error, unchanged = result["playlists"]
        assert error == {
            "playlist_id": "PLmissing",
            "title": "Gone",
            "error": "Playlist not found: PLmissing",
        }
        assert unchanged["changes"] == {} and not unchanged["applied"]
    else:
        assert "Error processing PLmissing: Playlist not found: PLmissing" in out
        assert "Sample Playlist: no changes" in out
    youtube.playlists().update.assert_not_called()


def test_import_reorders_using_item_ids(youtube, tmp_path) -> None:
    path = tmp_path / "edits.yaml"
    path.write_text("""playlists:
- id: PL123abc
  title: Sample Playlist
  description: A sample playlist for testing
  videos: [{id: second}, {id: first}]
""")
    items = youtube.playlistItems()
    items.list().execute.return_value = _items("first", "second")
    result = YtrixCLI(json_output=True, throttle=0).yaml2mlist(str(path))
    assert result["playlists"][0]["changes"] == {"videos_reordered": True}
    items.update.assert_called_once()
    body = items.update.call_args.kwargs["body"]
    assert body["id"] == "item-second" and body["snippet"]["position"] == 0
    youtube.playlists().update.assert_not_called()


def test_import_handles_disappeared_item_and_continues_after_bad_video(
    youtube, tmp_path, bad_request_error
) -> None:
    path = tmp_path / "edits.yaml"
    path.write_text("""playlists:
- id: PL123abc
  title: Sample Playlist
  description: A sample playlist for testing
  videos: [{id: invalid}, {id: good}]
""")
    items = youtube.playlistItems()
    items.list().execute.side_effect = [_items("gone", "remove"), _items("remove")]
    items.insert().execute.side_effect = [bad_request_error, {"id": "item-good"}]
    items.reset_mock()
    YtrixCLI(throttle=0).yaml2mlist(str(path))
    items.delete.assert_called_once_with(id="item-remove")
    assert [
        call.kwargs["body"]["snippet"]["resourceId"]["videoId"]
        for call in items.insert.call_args_list
    ] == ["invalid", "good"]


def test_export_missing_playlist_does_not_write_file(youtube, tmp_path) -> None:
    youtube.playlists().list().execute.return_value = {"items": []}
    path = tmp_path / "missing.yaml"
    with pytest.raises(ValueError, match="Playlist not found: PLmissing"):
        YtrixCLI().mlist2yaml("PLmissing", str(path))
    assert not path.exists()


@pytest.mark.parametrize("as_json", [False, True])
def test_import_reports_videos_that_could_not_be_added(
    youtube, sample_playlist_data, tmp_path, capsys, as_json
) -> None:
    path = tmp_path / "edits.yaml"
    path.write_text("""playlists:
- id: PL123abc
  title: Sample Playlist
  description: A sample playlist for testing
  videos:
  - {id: bad, title: Bad, channel: C, position: 0}
""")
    youtube.playlists().list().execute.return_value = {"items": [sample_playlist_data]}
    with patch("ytrix.api.add_video_to_playlist", side_effect=ValueError("rejected")):
        YtrixCLI(json_output=as_json).yaml2mlists(str(path))
    out = capsys.readouterr().out
    if as_json:
        playlist = json.loads(out)["playlists"][0]
        assert playlist["applied"] is False
        assert playlist["videos_failed"] == ["bad"]
    else:
        assert "Could not add: bad" in out
