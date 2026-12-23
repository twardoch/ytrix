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
        """Exports single playlist to YAML using the API for videos."""
        videos = [Video(id="v1", title="V1", channel="Ch", position=0)]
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
            patch("ytrix.api.get_playlist_videos", return_value=videos),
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
            patch("ytrix.api.get_playlist_videos", return_value=videos),
        ):
            cli_json.mlist2yaml("PLsingle")

        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["playlist"]["id"] == "PLsingle"
        assert parsed["playlist"]["title"] == "Single Playlist"
        assert len(parsed["playlist"]["videos"]) == 1

    def test_exports_private_playlist(
        self, cli: YtrixCLI, mock_config: Config, mock_youtube_client: MagicMock, tmp_path: Path
    ) -> None:
        """Private playlist membership uses authenticated API access."""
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
def test_export_details_uses_current_api_membership(
    youtube: MagicMock,
    sample_playlist_data: dict,
    as_json: bool,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    private = dict(sample_playlist_data, id="PLprivate", status={"privacyStatus": "private"})
    youtube.playlists().list().execute.return_value = {"items": [sample_playlist_data, private]}
    items = youtube.playlistItems()
    items.list().execute.side_effect = [_items("recent"), _items("private1")]
    items.reset_mock()
    path = tmp_path / "all.yaml"
    with patch("ytrix.extractor.extract_playlist") as extract:
        result = YtrixCLI(json_output=as_json).mlists2yaml(str(path), details=True)
    extract.assert_not_called()
    assert [call.kwargs["playlistId"] for call in items.list.call_args_list] == [
        "PL123abc",
        "PLprivate",
    ]
    if as_json:
        assert not path.exists()
        assert json.loads(capsys.readouterr().out) == result
        data = result
    else:
        assert result == str(path)
        assert "Found 2 playlists" in capsys.readouterr().out
        data = yaml.safe_load(path.read_text())
    assert [[v["id"] for v in p["videos"]] for p in data["playlists"]] == [
        ["recent"],
        ["private1"],
    ]


def test_export_single_playlist_as_json(
    youtube: MagicMock, capsys: pytest.CaptureFixture[str]
) -> None:
    youtube.playlistItems().list().execute.return_value = _items("recent", "vid2")
    with patch("ytrix.extractor.extract_playlist") as extract:
        result = YtrixCLI(json_output=True).mlist2yaml("PL123abc")
    extract.assert_not_called()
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


def test_failed_replacement_preserves_items_and_continues_additions(
    youtube: MagicMock, tmp_path: Path, bad_request_error: Exception
) -> None:
    path = tmp_path / "edits.yaml"
    path.write_text("""playlists:
- id: PL123abc
  title: Sample Playlist
  description: A sample playlist for testing
  videos: [{id: invalid}, {id: good}]
""")
    items = youtube.playlistItems()
    items.list().execute.return_value = _items("keep")
    items.insert().execute.side_effect = [bad_request_error, {"id": "item-good"}]
    items.reset_mock()
    YtrixCLI(throttle=0).yaml2mlist(str(path))
    items.delete.assert_not_called()
    items.update.assert_not_called()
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
@pytest.mark.parametrize("replace", [False, True])
def test_import_reports_videos_that_could_not_be_added(
    youtube: MagicMock,
    sample_playlist_data: dict,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    as_json: bool,
    replace: bool,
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
    if replace:
        youtube.playlistItems().list().execute.return_value = _items("keep")
    with patch("ytrix.api.add_video_to_playlist_raw", side_effect=ValueError("rejected")):
        YtrixCLI(json_output=as_json).yaml2mlists(str(path))
    out = capsys.readouterr().out
    if as_json:
        playlist = json.loads(out)["playlists"][0]
        assert playlist["applied"] is False
        assert playlist["videos_failed"] == ["bad"]
        assert playlist.get("removals_skipped", []) == (["keep"] if replace else [])
    else:
        assert "Could not add: bad" in out
        assert ("Skipped removals" in out) is replace


def test_invalid_second_playlist_blocks_all_writes(youtube: MagicMock, tmp_path: Path) -> None:
    path = tmp_path / "edit.yaml"
    path.write_text("""playlists:
- {id: PL123abc, title: Changed}
- {id: PLbad, title: Broken, videos: false}
""")
    with pytest.raises(ValueError, match="PLbad"):
        YtrixCLI().yaml2mlists(str(path))
    youtube.playlists().update.assert_not_called()
    youtube.playlistItems().delete.assert_not_called()


def test_detail_read_failure_preserves_file(
    youtube: MagicMock, sample_playlist_data: dict, tmp_path: Path
) -> None:
    path = tmp_path / "keep.yaml"
    path.write_text("original")
    youtube.playlists().list().execute.return_value = {
        "items": [sample_playlist_data, dict(sample_playlist_data, id="PL2")]
    }
    youtube.playlistItems().list().execute.side_effect = [_items("first"), OSError("offline")]
    with patch("ytrix.extractor.extract_playlist"), pytest.raises(OSError, match="offline"):
        YtrixCLI().mlists2yaml(str(path), details=True)
    assert path.read_text() == "original"


@pytest.mark.parametrize("dry_run", [True, False])
def test_import_reconciles_occurrences_before_reordering(
    youtube: MagicMock, tmp_path: Path, dry_run: bool
) -> None:
    path = tmp_path / "edits.yaml"
    path.write_text("""playlists:
- id: PL123abc
  title: Sample Playlist
  videos: [{id: C}, {id: C}, {id: A}]
""")
    items = youtube.playlistItems()
    before = _items("A", "A", "B")
    before["items"][1]["id"] = "extra-A"
    after = _items("A", "C", "C")
    after["items"][2]["id"] = "extra-C"
    items.list().execute.side_effect = [before, before, after]
    items.insert().execute.side_effect = [{"id": "item-C"}, {"id": "extra-C"}]
    items.reset_mock()
    result = YtrixCLI(json_output=True, throttle=0).yaml2mlists(str(path), dry_run=dry_run)
    playlist = result["playlists"][0]
    assert playlist["changes"] == {
        "videos_added": ["C", "C"],
        "videos_removed": ["A", "B"],
        "videos_reordered": True,
    }
    assert playlist["applied"] is not dry_run
    if dry_run:
        assert playlist["video_order"] == ["C", "C", "A"]
        items.insert.assert_not_called()
        items.delete.assert_not_called()
        items.update.assert_not_called()
        return
    assert [name for name, _, _ in items.method_calls if name != "list"] == [
        "insert",
        "insert",
        "delete",
        "delete",
        "update",
        "update",
    ]
    assert {call.kwargs["id"] for call in items.delete.call_args_list} == {"extra-A", "item-B"}
    moves = [call.kwargs["body"] for call in items.update.call_args_list]
    assert [(move["id"], move["snippet"]["position"]) for move in moves] == [
        ("item-C", 0),
        ("extra-C", 1),
    ]


def test_reorder_moves_distinct_items_for_repeated_id(youtube: MagicMock, tmp_path: Path) -> None:
    path = tmp_path / "edit.yaml"
    path.write_text(
        "playlists: [{id: PL123abc, title: Sample Playlist, videos: [{id: A}, {id: A}, {id: B}]}]"
    )
    items = youtube.playlistItems()
    before = _items("B", "A", "A")
    before["items"][2]["id"] = "other-A"
    items.list().execute.return_value = before
    YtrixCLI(json_output=True, throttle=0).yaml2mlists(str(path))
    assert [call.kwargs["body"]["id"] for call in items.update.call_args_list] == [
        "item-A",
        "other-A",
    ]


def test_disappeared_duplicate_does_not_remove_last_copy(
    youtube: MagicMock, tmp_path: Path
) -> None:
    path = tmp_path / "edit.yaml"
    path.write_text("playlists: [{id: PL123abc, videos: [{id: A}]}]")
    items = youtube.playlistItems()
    items.list().execute.side_effect = [_items("A", "A", "remove"), _items("A", "remove")]
    YtrixCLI(throttle=0).yaml2mlists(str(path))
    items.delete.assert_called_once_with(id="item-remove")


def test_dry_run_shows_requested_order(
    youtube: MagicMock, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "edit.yaml"
    path.write_text("playlists: [{id: PL123abc, videos: [{id: C}, {id: A}]}]")
    youtube.playlistItems().list().execute.return_value = _items("A", "B")
    YtrixCLI().yaml2mlists(str(path), dry_run=True)
    assert "video_order: ['C', 'A']" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("before", "after", "operations"),
    [
        ("private", "unlisted", ["insert", "delete", "update"]),
        ("unlisted", "public", ["insert", "delete", "update"]),
        ("public", "private", ["update", "insert", "delete"]),
    ],
)
def test_import_privacy_order(
    youtube: MagicMock,
    tmp_path: Path,
    sample_playlist_data: dict,
    before: str,
    after: str,
    operations: list[str],
) -> None:
    path = tmp_path / "edit.yaml"
    path.write_text(f"playlists: [{{id: PL123abc, privacy: {after}, videos: [{{id: new}}]}}]")
    sample_playlist_data["status"]["privacyStatus"] = before
    youtube.playlistItems().list().execute.side_effect = [
        _items("old"),
        _items("old", "new"),
        _items("new"),
    ]
    youtube.reset_mock()
    result = YtrixCLI(json_output=True, throttle=0).yaml2mlists(str(path))
    assert result["playlists"][0]["applied"]
    assert [
        name.split(".")[-1]
        for name, _, _ in youtube.mock_calls
        if name.endswith((".insert", ".delete", ".update"))
    ] == operations
    assert youtube.playlists().update.call_args.kwargs["body"]["status"]["privacyStatus"] == after


def test_failed_replacement_preserves_private_playlist(
    youtube: MagicMock, tmp_path: Path, sample_playlist_data: dict, bad_request_error: Exception
) -> None:
    path = tmp_path / "edit.yaml"
    path.write_text("playlists: [{id: PL123abc, privacy: public, videos: [{id: new}]}]")
    sample_playlist_data["status"]["privacyStatus"] = "private"
    items = youtube.playlistItems()
    items.list().execute.return_value = _items("unlisted")
    items.insert().execute.side_effect = bad_request_error
    result = YtrixCLI(json_output=True, throttle=0).yaml2mlist(str(path))
    assert result["playlists"][0]["applied"] is False
    items.delete.assert_not_called()
    youtube.playlists().update.assert_not_called()


def test_duplicate_playlist_blocks_all_writes(
    youtube: MagicMock, tmp_path: Path, sample_playlist_data: dict, bad_request_error: Exception
) -> None:
    path = tmp_path / "edit.yaml"
    path.write_text("""playlists:
- {id: PL123abc, videos: [{id: B}]}
- {id: PL123abc, privacy: public}
""")
    sample_playlist_data["status"]["privacyStatus"] = "private"
    items = youtube.playlistItems()
    items.list().execute.return_value = _items("A")
    items.insert().execute.side_effect = bad_request_error
    youtube.reset_mock()
    with pytest.raises(ValueError, match="Duplicate playlist ID: PL123abc"):
        YtrixCLI(throttle=0).yaml2mlists(str(path))
    items.insert.assert_not_called()
    items.delete.assert_not_called()
    youtube.playlists().update.assert_not_called()


@pytest.mark.parametrize("committed", [True, False])
@pytest.mark.parametrize("timeout", [True, False])
@pytest.mark.parametrize("additions", [1, 2])
def test_import_reconciles_ambiguous_additions(
    youtube: MagicMock,
    tmp_path: Path,
    server_error: Exception,
    committed: bool,
    timeout: bool,
    additions: int,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = tmp_path / "edit.yaml"
    videos = [{"id": "A"} for _ in range(1 + additions)]
    path.write_text(yaml.safe_dump({"playlists": [{"id": "PL123abc", "videos": videos}]}))
    items = youtube.playlistItems()
    membership = ["A"]
    execute = items.insert().execute

    def insert() -> dict[str, str]:
        if execute.call_count == additions:
            if committed:
                membership.append("A")
            raise TimeoutError() if timeout else server_error
        membership.append("A")
        return {"id": "item-A"}

    items.list().execute.side_effect = lambda: _items(*membership)
    execute.side_effect = insert
    with patch("ytrix.api.time.sleep"):
        result = YtrixCLI(json_output=True, throttle=0).yaml2mlist(str(path))
    assert json.loads(capsys.readouterr().out) == result
    playlist = result["playlists"][0]
    assert playlist["applied"] is committed
    if not committed:
        membership.append("A")  # The server commits after the reconciliation read.
        assert playlist["videos_failed"] == ["A"]
        assert "Check" in playlist["error"] and "rerun" in playlist["error"]
    assert membership == ["A"] * (1 + additions)
    assert items.list().execute.call_count == 2
    assert execute.call_count == additions


def test_unconfirmed_occurrence_blocks_further_copies(youtube: MagicMock, tmp_path: Path) -> None:
    path = tmp_path / "edit.yaml"
    path.write_text("playlists: [{id: PL123abc, videos: [{id: A}, {id: A}, {id: A}]}]")
    items = youtube.playlistItems()
    items.list().execute.return_value = _items("A")
    items.insert().execute.side_effect = TimeoutError()
    result = YtrixCLI(json_output=True, throttle=0).yaml2mlist(str(path))
    assert result["playlists"][0]["videos_failed"] == ["A"]
    assert items.insert().execute.call_count == 1


@pytest.mark.parametrize("as_json", [False, True])
@pytest.mark.parametrize("read_fails", [False, True])
def test_import_stops_after_unconfirmed_insert(
    youtube: MagicMock,
    tmp_path: Path,
    read_fails: bool,
    as_json: bool,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = tmp_path / "edit.yaml"
    path.write_text("playlists: [{id: PL123abc, videos: [{id: A}]}]")
    items = youtube.playlistItems()
    items.list().execute.side_effect = [
        _items("old"),
        TimeoutError() if read_fails else _items("old"),
    ]
    items.insert().execute.side_effect = TimeoutError()
    with patch("ytrix.api.time.sleep"):
        YtrixCLI(json_output=as_json, throttle=0).yaml2mlist(str(path))
    assert items.insert().execute.call_count == 1
    assert items.list().execute.call_count == 2
    output = capsys.readouterr().out
    if as_json:
        assert json.loads(output)["playlists"][0]["videos_failed"] == ["A"]
    else:
        assert "Could not add: A" in output
    assert "Check" in output and "rerun" in output
    items.delete.assert_not_called()


def test_import_checks_membership_before_exposing_playlist(
    youtube: MagicMock, tmp_path: Path, sample_playlist_data: dict
) -> None:
    path = tmp_path / "edit.yaml"
    path.write_text("playlists: [{id: PL123abc, privacy: public, videos: []}]")
    sample_playlist_data["status"]["privacyStatus"] = "private"
    items = youtube.playlistItems()
    items.list().execute.side_effect = [_items("old"), _items("old"), _items("unexpected")]
    result = YtrixCLI(json_output=True, throttle=0).yaml2mlist(str(path))
    items.delete.assert_called_once_with(id="item-old")
    youtube.playlists().update.assert_not_called()
    assert "membership" in result["playlists"][0]["error"]


def test_import_privacy_without_videos_preserves_membership(
    youtube: MagicMock, tmp_path: Path, sample_playlist_data: dict
) -> None:
    path = tmp_path / "edit.yaml"
    path.write_text("playlists: [{id: PL123abc, title: Shared, privacy: unlisted}]")
    sample_playlist_data["status"]["privacyStatus"] = "private"
    items = youtube.playlistItems()
    items.list().execute.return_value = _items("keep")
    items.reset_mock()
    result = YtrixCLI(json_output=True, throttle=0).yaml2mlist(str(path))
    assert result["playlists"][0]["applied"]
    body = youtube.playlists().update.call_args.kwargs["body"]
    assert body["snippet"]["title"] == "Shared"
    assert body["status"]["privacyStatus"] == "unlisted"
    items.delete.assert_not_called()
    items.insert.assert_not_called()
