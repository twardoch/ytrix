"""Tests for ytrix.api with mocked YouTube API client."""
# this_file: tests/test_api.py

import json
import os
import time
from collections.abc import Callable
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from googleapiclient.errors import HttpError

from ytrix import quota
from ytrix.api import (
    APIError,
    ErrorCategory,
    PlaylistItem,
    Throttler,
    _is_retryable_error,
    add_video_to_playlist,
    add_video_to_playlist_raw,
    classify_error,
    create_playlist,
    create_playlist_raw,
    get_credentials,
    get_playlist_items,
    get_playlist_videos,
    get_playlist_with_videos,
    get_throttle_delay,
    get_youtube_client,
    list_my_playlists,
    remove_video_from_playlist,
    reorder_playlist_videos,
    set_throttle_delay,
    update_playlist,
    update_playlist_item_position,
)
from ytrix.config import Config, OAuthConfig
from ytrix.projects import ProjectManager


@pytest.fixture
def mock_client() -> MagicMock:
    """Create a mock YouTube API client."""
    return MagicMock()


class TestCreatePlaylist:
    """Tests for create_playlist function."""

    def test_creates_playlist_with_defaults(self, mock_client: MagicMock) -> None:
        """Creates playlist with default privacy."""
        mock_client.playlists().insert().execute.return_value = {"id": "PLnew123"}

        result = create_playlist(mock_client, "Test Playlist")

        assert result == "PLnew123"
        mock_client.playlists().insert.assert_called()

    def test_creates_playlist_with_description(self, mock_client: MagicMock) -> None:
        """Creates playlist with description."""
        mock_client.playlists().insert().execute.return_value = {"id": "PLnew"}

        create_playlist(mock_client, "Test", description="My description")

        call_kwargs = mock_client.playlists().insert.call_args
        body = call_kwargs.kwargs.get("body", call_kwargs[1].get("body", {}))
        assert body["snippet"]["description"] == "My description"

    def test_creates_unlisted_playlist(self, mock_client: MagicMock) -> None:
        """Creates unlisted playlist."""
        mock_client.playlists().insert().execute.return_value = {"id": "PLnew"}

        create_playlist(mock_client, "Test", privacy="unlisted")

        call_kwargs = mock_client.playlists().insert.call_args
        body = call_kwargs.kwargs.get("body", call_kwargs[1].get("body", {}))
        assert body["status"]["privacyStatus"] == "unlisted"


@pytest.mark.parametrize(
    ("write", "resource", "args", "expected"),
    [
        (create_playlist, "playlists", ("New",), "PLnew123"),
        (create_playlist_raw, "playlists", ("New",), "PLnew123"),
        (add_video_to_playlist, "playlistItems", ("PL1", "vid"), "PLI123"),
        (add_video_to_playlist_raw, "playlistItems", ("PL1", "vid"), "PLI123"),
    ],
)
def test_quota_save_failure_never_repeats_insert(
    mock_youtube_client: MagicMock,
    write: Callable[..., str],
    resource: str,
    args: tuple[str, ...],
    expected: str,
) -> None:
    config = Config(channel_id="UC1", oauth=OAuthConfig(client_id="id", client_secret="secret"))
    manager = ProjectManager(config)
    quota.get_tracker().on_record = manager.record_quota
    with (
        patch.object(manager, "_save_state", side_effect=[OSError("disk full"), None]),
        patch("ytrix.quota.logger.warning") as warn,
        patch("ytrix.api.time.sleep"),
    ):
        assert write(mock_youtube_client, *args) == expected

    warn.assert_called_once()
    getattr(mock_youtube_client, resource)().insert().execute.assert_called_once_with()
    assert manager.current_state.quota_used == quota.get_tracker().used == 50


class TestUpdatePlaylist:
    """Tests for update_playlist function."""

    def test_updates_title(self, mock_client: MagicMock) -> None:
        """Updates playlist title."""
        mock_client.playlists().list().execute.return_value = {
            "items": [
                {
                    "id": "PL123",
                    "snippet": {"title": "Old Title", "description": ""},
                    "status": {"privacyStatus": "public"},
                }
            ]
        }

        update_playlist(mock_client, "PL123", title="New Title")

        mock_client.playlists().update.assert_called()

    def test_raises_when_playlist_not_found(self, mock_client: MagicMock) -> None:
        """Raises ValueError when playlist not found."""
        mock_client.playlists().list().execute.return_value = {"items": []}

        with pytest.raises(ValueError, match="Playlist not found"):
            update_playlist(mock_client, "PLbad", title="New")


class TestAddVideoToPlaylist:
    """Tests for add_video_to_playlist function."""

    def test_adds_video_returns_item_id(self, mock_client: MagicMock) -> None:
        """Adds video and returns playlistItem ID."""
        mock_client.playlistItems().insert().execute.return_value = {"id": "item123"}

        result = add_video_to_playlist(mock_client, "PL123", "vid456")

        assert result == "item123"


class TestRemoveVideoFromPlaylist:
    """Tests for remove_video_from_playlist function."""

    def test_removes_video(self, mock_client: MagicMock) -> None:
        """Removes video by item ID."""
        remove_video_from_playlist(mock_client, "item123")


class TestListMyPlaylists:
    """Tests for list_my_playlists function."""

    def test_own_playlists_use_authenticated_account(self, mock_client: MagicMock) -> None:
        mock_client.playlists().list().execute.return_value = {"items": []}
        assert list_my_playlists(mock_client) == []
        mock_client.playlists().list.assert_called_with(
            part="snippet,status", mine=True, maxResults=50, pageToken=None
        )

    def test_returns_playlists(self, mock_client: MagicMock) -> None:
        """Returns list of playlists."""
        mock_client.playlists().list().execute.return_value = {
            "items": [
                {
                    "id": "PL1",
                    "snippet": {"title": "Playlist 1", "description": "Desc 1"},
                    "status": {"privacyStatus": "public"},
                },
                {
                    "id": "PL2",
                    "snippet": {"title": "Playlist 2"},
                    "status": {"privacyStatus": "unlisted"},
                },
            ]
        }

        result = list_my_playlists(mock_client, "UC123")

        assert len(result) == 2
        assert result[0].id == "PL1"
        assert result[0].title == "Playlist 1"
        assert result[1].privacy == "unlisted"

    def test_handles_pagination(self, mock_client: MagicMock) -> None:
        """Handles paginated results."""
        mock_client.playlists().list().execute.side_effect = [
            {
                "items": [
                    {"id": "PL1", "snippet": {"title": "P1"}, "status": {"privacyStatus": "public"}}
                ],
                "nextPageToken": "token123",
            },
            {
                "items": [
                    {"id": "PL2", "snippet": {"title": "P2"}, "status": {"privacyStatus": "public"}}
                ],
            },
        ]

        result = list_my_playlists(mock_client, "UC123")

        assert len(result) == 2


class TestGetPlaylistItems:
    """Tests for get_playlist_items function."""

    def test_returns_items_with_ids(self, mock_client: MagicMock) -> None:
        """Returns PlaylistItem objects with item IDs."""
        mock_client.playlistItems().list().execute.return_value = {
            "items": [
                {
                    "id": "itemA",
                    "snippet": {
                        "resourceId": {"videoId": "vid1"},
                        "title": "Video 1",
                        "videoOwnerChannelTitle": "Channel",
                    },
                },
                {
                    "id": "itemB",
                    "snippet": {
                        "resourceId": {"videoId": "vid2"},
                        "title": "Video 2",
                    },
                },
            ]
        }

        result = get_playlist_items(mock_client, "PL123")

        assert len(result) == 2
        assert isinstance(result[0], PlaylistItem)
        assert result[0].item_id == "itemA"
        assert result[0].video_id == "vid1"
        assert result[0].position == 0
        assert result[1].position == 1


class TestGetPlaylistVideos:
    """Tests for get_playlist_videos function."""

    def test_returns_videos(self, mock_client: MagicMock) -> None:
        """Returns Video objects."""
        mock_client.playlistItems().list().execute.return_value = {
            "items": [
                {
                    "id": "item1",
                    "snippet": {
                        "resourceId": {"videoId": "vid1"},
                        "title": "Video 1",
                        "videoOwnerChannelTitle": "Ch",
                    },
                }
            ]
        }

        result = get_playlist_videos(mock_client, "PL123")

        assert len(result) == 1
        assert result[0].id == "vid1"
        assert result[0].title == "Video 1"


class TestGetPlaylistWithVideos:
    """Tests for get_playlist_with_videos function."""

    def test_returns_playlist_with_videos(self, mock_client: MagicMock) -> None:
        """Returns complete playlist with videos."""
        mock_client.playlists().list().execute.return_value = {
            "items": [
                {
                    "id": "PL123",
                    "snippet": {"title": "My Playlist", "description": "Desc"},
                    "status": {"privacyStatus": "public"},
                }
            ]
        }
        mock_client.playlistItems().list().execute.return_value = {
            "items": [
                {
                    "id": "item1",
                    "snippet": {
                        "resourceId": {"videoId": "vid1"},
                        "title": "V1",
                    },
                }
            ]
        }

        result = get_playlist_with_videos(mock_client, "PL123")

        assert result.id == "PL123"
        assert result.title == "My Playlist"
        assert len(result.videos) == 1

    def test_raises_when_not_found(self, mock_client: MagicMock) -> None:
        """Raises ValueError when playlist not found."""
        mock_client.playlists().list().execute.return_value = {"items": []}

        with pytest.raises(ValueError, match="Playlist not found"):
            get_playlist_with_videos(mock_client, "PLbad")


class TestUpdatePlaylistItemPosition:
    """Tests for update_playlist_item_position function."""

    def test_updates_position(self, mock_client: MagicMock) -> None:
        """Updates item position via API."""
        with patch("ytrix.api.record_quota") as record:
            update_playlist_item_position(mock_client, "PL123", "itemA", "vid1", 5)
        record.assert_called_once_with("playlistItems.update")

        mock_client.playlistItems().update.assert_called()
        call_kwargs = mock_client.playlistItems().update.call_args
        body = call_kwargs.kwargs.get("body", call_kwargs[1].get("body", {}))
        assert body["snippet"]["position"] == 5


class TestReorderPlaylistVideos:
    """Tests for reorder_playlist_videos function."""

    def test_reorders_videos(self, mock_client: MagicMock) -> None:
        """Reorders videos to match new order."""
        # Current order: vid1 (pos 0), vid2 (pos 1)
        mock_client.playlistItems().list().execute.return_value = {
            "items": [
                {"id": "itemA", "snippet": {"resourceId": {"videoId": "vid1"}, "title": "V1"}},
                {"id": "itemB", "snippet": {"resourceId": {"videoId": "vid2"}, "title": "V2"}},
            ]
        }

        # New order: vid2, vid1
        reorder_playlist_videos(mock_client, "PL123", ["vid2", "vid1"])

        # Should have called update to move vid2 to position 0
        mock_client.playlistItems().update.assert_called()

    def test_skips_videos_not_in_playlist(self, mock_client: MagicMock) -> None:
        """Skips videos not found in playlist."""
        mock_client.playlistItems().list().execute.return_value = {
            "items": [
                {"id": "itemA", "snippet": {"resourceId": {"videoId": "vid1"}, "title": "V1"}},
            ]
        }

        # vid2 not in playlist - should not raise
        reorder_playlist_videos(mock_client, "PL123", ["vid2", "vid1"])


class TestThrottler:
    """Tests for Throttler class."""

    def test_default_delay(self) -> None:
        """Default delay is 200ms."""
        throttler = Throttler()
        assert throttler.delay_ms == 200

    def test_custom_delay(self) -> None:
        """Can set custom delay."""
        throttler = Throttler(delay_ms=500)
        assert throttler.delay_ms == 500

    def test_delay_setter(self) -> None:
        """Can change delay after creation."""
        throttler = Throttler(delay_ms=100)
        throttler.delay_ms = 300
        assert throttler.delay_ms == 300

    def test_delay_cannot_be_negative(self) -> None:
        """Negative delay is clamped to 0."""
        throttler = Throttler(delay_ms=100)
        throttler.delay_ms = -50
        assert throttler.delay_ms == 0

    def test_wait_with_zero_delay(self) -> None:
        """Wait does nothing with 0 delay."""
        throttler = Throttler(delay_ms=0)
        start = time.monotonic()
        throttler.wait()
        throttler.wait()
        elapsed = time.monotonic() - start
        assert elapsed < 0.01  # Should be nearly instant

    def test_wait_enforces_delay(self) -> None:
        """Wait enforces minimum delay between calls."""
        throttler = Throttler(delay_ms=50)
        throttler.wait()  # First call sets baseline
        start = time.monotonic()
        throttler.wait()  # Should wait ~50ms
        elapsed_ms = (time.monotonic() - start) * 1000
        assert elapsed_ms >= 40  # Allow some timing tolerance

    def test_increase_delay(self) -> None:
        """Increase delay doubles by default."""
        throttler = Throttler(delay_ms=100)
        throttler.increase_delay()
        assert throttler.delay_ms == 200

    def test_increase_delay_with_max(self) -> None:
        """Increase delay respects max limit."""
        throttler = Throttler(delay_ms=3000)
        throttler.increase_delay(max_ms=5000)
        assert throttler.delay_ms == 5000


class TestThrottleGlobalFunctions:
    """Tests for global throttle functions."""

    def test_set_and_get_throttle_delay(self) -> None:
        """Can set and get global throttle delay."""
        original = get_throttle_delay()
        try:
            set_throttle_delay(500)
            assert get_throttle_delay() == 500
        finally:
            set_throttle_delay(original)


class TestErrorHandling:
    """Tests for error detection functions."""

    def _make_http_error(self, status: int, reason: str = "quotaExceeded") -> HttpError:
        """Create a mock HttpError."""
        resp = MagicMock()
        resp.status = status
        content = json.dumps({"error": {"errors": [{"reason": reason}]}}).encode()
        return HttpError(resp, content, uri="https://api.example.com")

    def test_429_is_retryable(self) -> None:
        """429 rate limit is retryable."""
        error = self._make_http_error(429, "rateLimitExceeded")
        assert _is_retryable_error(error) is True

    def test_500_is_retryable(self) -> None:
        """5xx server errors are retryable."""
        error = self._make_http_error(500, "internalError")
        assert _is_retryable_error(error) is True

    def test_403_quota_exceeded_not_retryable(self) -> None:
        """403 quotaExceeded is NOT retryable."""
        error = self._make_http_error(403, "quotaExceeded")
        assert _is_retryable_error(error) is False

    def test_400_not_retryable(self) -> None:
        """400 client errors are not retryable."""
        error = self._make_http_error(400, "badRequest")
        assert _is_retryable_error(error) is False


class TestClassifyError:
    """Tests for classify_error function and ErrorCategory enum."""

    def _make_http_error(self, status: int, reason: str = "unknown") -> HttpError:
        """Create a mock HttpError."""
        resp = MagicMock()
        resp.status = status
        resp.reason = f"Error: {reason}"
        content = json.dumps({"error": {"errors": [{"reason": reason}]}}).encode()
        return HttpError(resp, content, uri="https://api.example.com")

    def test_classifies_429_as_rate_limited(self) -> None:
        """429 errors are classified as RATE_LIMITED."""
        error = self._make_http_error(429, "rateLimitExceeded")
        result = classify_error(error)
        assert result.category == ErrorCategory.RATE_LIMITED
        assert result.retryable is True
        assert "rate limit" in result.message.lower()

    def test_classifies_403_quota_as_quota_exceeded(self) -> None:
        """403 quotaExceeded is classified as QUOTA_EXCEEDED."""
        error = self._make_http_error(403, "quotaExceeded")
        result = classify_error(error)
        assert result.category == ErrorCategory.QUOTA_EXCEEDED
        assert result.retryable is False
        assert "midnight PT" in result.user_action

    def test_classifies_403_forbidden_as_permission_denied(self) -> None:
        """403 forbidden (not quota) is classified as PERMISSION_DENIED."""
        error = self._make_http_error(403, "forbidden")
        result = classify_error(error)
        assert result.category == ErrorCategory.PERMISSION_DENIED
        assert "ytrix projects_auth" in result.user_action
        assert result.retryable is False

    def test_classifies_404_as_not_found(self) -> None:
        """404 errors are classified as NOT_FOUND."""
        error = self._make_http_error(404, "playlistNotFound")
        result = classify_error(error)
        assert result.category == ErrorCategory.NOT_FOUND
        assert result.retryable is False

    def test_classifies_400_as_invalid_request(self) -> None:
        """400 errors are classified as INVALID_REQUEST."""
        error = self._make_http_error(400, "badRequest")
        result = classify_error(error)
        assert result.category == ErrorCategory.INVALID_REQUEST
        assert result.retryable is False

    def test_classifies_500_as_server_error(self) -> None:
        """5xx errors are classified as SERVER_ERROR."""
        error = self._make_http_error(500, "internalError")
        result = classify_error(error)
        assert result.category == ErrorCategory.SERVER_ERROR
        assert result.retryable is True

    def test_classifies_502_as_server_error(self) -> None:
        """502 gateway errors are also SERVER_ERROR."""
        error = self._make_http_error(502, "badGateway")
        result = classify_error(error)
        assert result.category == ErrorCategory.SERVER_ERROR
        assert result.retryable is True

    def test_classifies_connection_error_as_network_error(self) -> None:
        """ConnectionError is classified as NETWORK_ERROR."""
        error = ConnectionError("Connection refused")
        result = classify_error(error)
        assert result.category == ErrorCategory.NETWORK_ERROR
        assert result.retryable is True

    def test_classifies_timeout_as_network_error(self) -> None:
        """TimeoutError is classified as NETWORK_ERROR."""
        error = TimeoutError("Connection timed out")
        result = classify_error(error)
        assert result.category == ErrorCategory.NETWORK_ERROR
        assert result.retryable is True

    def test_classifies_unknown_exception_as_unknown(self) -> None:
        """Unknown exceptions are classified as UNKNOWN."""
        error = ValueError("Something unexpected")
        result = classify_error(error)
        assert result.category == ErrorCategory.UNKNOWN
        assert result.retryable is False

    def test_api_error_str_representation(self) -> None:
        """APIError has useful string representation."""
        error = APIError(
            category=ErrorCategory.RATE_LIMITED,
            message="Rate limit hit",
            retryable=True,
            user_action="Wait and retry",
        )
        assert "RATE_LIMITED" in str(error)
        assert "Rate limit hit" in str(error)

    def test_retryable_error_check_uses_classify_error(self) -> None:
        """_is_retryable_error uses classify_error internally."""
        error_429 = self._make_http_error(429, "rateLimitExceeded")
        error_403 = self._make_http_error(403, "quotaExceeded")

        # 429 should be retryable
        assert _is_retryable_error(error_429) is True
        # 403 quota should not be retryable
        assert _is_retryable_error(error_403) is False


class TestUpdatePlaylistFields:
    """Tests for update_playlist with different field combinations."""

    def test_updates_description_only(self, mock_client: MagicMock) -> None:
        """Updates only description field."""
        mock_client.playlists().list().execute.return_value = {
            "items": [
                {
                    "id": "PL123",
                    "snippet": {"title": "Test", "description": "Old desc"},
                    "status": {"privacyStatus": "public"},
                }
            ]
        }

        update_playlist(mock_client, "PL123", description="New description")

        call_args = mock_client.playlists().update.call_args
        body = call_args.kwargs.get("body", call_args[1].get("body", {}))
        assert body["snippet"]["description"] == "New description"
        assert body["snippet"]["title"] == "Test"  # Unchanged

    def test_updates_privacy_only(self, mock_client: MagicMock) -> None:
        """Updates only privacy field."""
        mock_client.playlists().list().execute.return_value = {
            "items": [
                {
                    "id": "PL123",
                    "snippet": {"title": "Test", "description": "Desc"},
                    "status": {"privacyStatus": "public"},
                }
            ]
        }

        update_playlist(mock_client, "PL123", privacy="private")

        call_args = mock_client.playlists().update.call_args
        body = call_args.kwargs.get("body", call_args[1].get("body", {}))
        assert body["status"]["privacyStatus"] == "private"


class TestGetCredentials:
    """Tests for get_credentials function."""

    def test_refreshes_then_reuses_expired_credentials(self) -> None:
        """Refresh once, tighten permissions, and load the saved token offline."""
        from ytrix.config import Config, get_token_path

        config = Config(channel_id="UC123")
        token_path = get_token_path()
        token_path.write_text(
            json.dumps(
                {
                    "token": "expired",
                    "refresh_token": "rt",
                    "client_id": "id1",
                    "client_secret": "s1",
                    "expiry": "2000-01-01T00:00:00Z",
                }
            )
        )
        token_path.chmod(0o644)
        with patch("google.auth.transport.requests.Request") as request:
            request.return_value.return_value = MagicMock(
                status=200, data=b'{"access_token":"new","expires_in":3600}'
            )
            inode = token_path.stat().st_ino
            assert get_credentials(config).token == "new"
            assert token_path.stat().st_ino != inode
            assert get_credentials(config).token == "new"
            request.return_value.assert_called_once()

        assert token_path.stat().st_mode & 0o777 == 0o600
        assert json.loads(token_path.read_text())["token"] == "new"

    @pytest.mark.parametrize("year", [2000, 2099])
    def test_changed_client_requires_new_authorization(self, year: int) -> None:
        from ytrix.config import get_token_path

        config = Config(
            channel_id="UC123", oauth=OAuthConfig(client_id="new", client_secret="secret")
        )
        token = get_token_path()
        token.write_text(
            json.dumps(
                {
                    "token": "old-token",
                    "refresh_token": "rt",
                    "client_id": "old",
                    "client_secret": "s",
                    "expiry": f"{year}-01-01T00:00:00Z",
                }
            )
        )
        with (
            patch("google.oauth2.credentials.Credentials.refresh") as refresh,
            patch("ytrix.auth.InstalledAppFlow.run_local_server") as authorize,
        ):
            authorize.return_value.to_json.return_value = '{"token": "new-token"}'
            assert get_credentials(config) is authorize.return_value
        refresh.assert_not_called()
        assert json.loads(token.read_text())["token"] == "new-token"

    def test_reused_token_is_private(self) -> None:
        from ytrix.config import get_token_path

        config = Config(channel_id="UC123", oauth=OAuthConfig(client_id="id", client_secret="s"))
        token = get_token_path()
        token.write_text(
            json.dumps(
                {
                    "token": "valid",
                    "refresh_token": "rt",
                    "client_id": "id",
                    "client_secret": "s",
                    "expiry": "2099-01-01T00:00:00Z",
                }
            )
        )
        token.chmod(0o644)
        assert get_credentials(config).token == "valid"
        assert token.stat().st_mode & 0o777 == 0o600

    def test_new_token_is_private_before_writing(self, tmp_path: Path) -> None:
        """A new token must never be readable by other users."""
        from ytrix.config import Config, OAuthConfig

        config = Config(
            channel_id="UC123", oauth=OAuthConfig(client_id="id", client_secret="secret")
        )
        token = tmp_path / "token.json"
        replace = os.replace

        def check_private(source: str, dest: Path) -> None:
            assert Path(source).parent == dest.parent
            assert Path(source).stat().st_mode & 0o777 == 0o600
            assert not dest.exists()
            replace(source, dest)

        with (
            patch("ytrix.api.get_token_path", return_value=token),
            patch("ytrix.auth.InstalledAppFlow.from_client_config") as flow,
            patch("ytrix.config.os.replace", side_effect=check_private) as save,
        ):
            flow.return_value.run_local_server.return_value.to_json.return_value = (
                '{"token": "new"}'
            )
            get_credentials(config)
        save.assert_called_once()
        assert token.stat().st_mode & 0o777 == 0o600
        assert json.loads(token.read_text()) == {"token": "new"}

    def test_raises_on_missing_oauth_config(self, tmp_path: Path) -> None:
        """Raises ValueError when oauth config is missing."""
        from ytrix.config import Config

        config = Config(channel_id="UC123")  # No oauth
        token_path = tmp_path / "token.json"
        # No token file exists

        with (
            patch("ytrix.api.get_token_path", return_value=token_path),
            pytest.raises(ValueError, match="No OAuth credentials configured"),
        ):
            get_credentials(config)


class TestGetYoutubeClient:
    """Tests for get_youtube_client function."""

    def test_legacy_client_uses_configured_proxy(self, monkeypatch) -> None:
        monkeypatch.setenv("WEBSHARE_PROXY_USER", "testuser")
        monkeypatch.setenv("WEBSHARE_PROXY_PASS", "testpass")
        monkeypatch.setenv("WEBSHARE_DOMAIN_NAME", "proxy.example.com")
        monkeypatch.setenv("WEBSHARE_PROXY_PORT", "8080")
        monkeypatch.setenv("no_proxy", "")
        config = Config(channel_id="UC123", oauth=OAuthConfig(client_id="id", client_secret="s"))
        with patch("ytrix.api.get_credentials"), patch("googleapiclient.discovery.build") as build:
            get_youtube_client(config)
        proxy = build.call_args.kwargs["http"].http.proxy_info
        assert proxy.isgood() and proxy.proxy_host == "proxy.example.com"

    def test_builds_client_with_credentials(self, tmp_path: Path) -> None:
        """Builds YouTube client with credentials."""
        from ytrix.config import Config, OAuthConfig

        config = Config(
            channel_id="UC123",
            oauth=OAuthConfig(client_id="id", client_secret="s"),
        )
        mock_creds = MagicMock()
        mock_client = MagicMock()

        with (
            patch("ytrix.api.get_credentials", return_value=mock_creds),
            patch("googleapiclient.discovery.build", return_value=mock_client) as mock_build,
        ):
            result = get_youtube_client(config)
            mock_build.assert_called_once_with(
                "youtube", "v3", http=mock_build.call_args.kwargs["http"]
            )
            assert mock_build.call_args.kwargs["http"].credentials is mock_creds
            assert result is mock_client


class TestReorderPositionLogic:
    """Tests for reorder_playlist_videos position shifting logic."""

    def test_reorder_moves_item_backward(self, mock_client: MagicMock) -> None:
        """Moving item to earlier position shifts other items forward."""
        # Setup: 3 items at positions 0, 1, 2
        mock_items = [
            PlaylistItem(item_id="item0", video_id="vid0", title="V0", channel="C", position=0),
            PlaylistItem(item_id="item1", video_id="vid1", title="V1", channel="C", position=1),
            PlaylistItem(item_id="item2", video_id="vid2", title="V2", channel="C", position=2),
        ]
        mock_client.playlistItems().list().execute.return_value = {
            "items": [
                {
                    "id": item.item_id,
                    "snippet": {
                        "resourceId": {"videoId": item.video_id},
                        "title": item.title,
                        "videoOwnerChannelTitle": item.channel,
                    },
                }
                for item in mock_items
            ]
        }

        # Move vid2 to position 0 (backward move)
        new_order = ["vid2", "vid0", "vid1"]
        reorder_playlist_videos(mock_client, "PL123", new_order)

        # Should have called update for vid2 moving to position 0
        mock_client.playlistItems().update.assert_called()

    def test_reorder_moves_item_forward(self, mock_client: MagicMock) -> None:
        """Moving item to later position shifts other items backward."""
        # Setup: 3 items at positions 0, 1, 2
        mock_items = [
            PlaylistItem(item_id="item0", video_id="vid0", title="V0", channel="C", position=0),
            PlaylistItem(item_id="item1", video_id="vid1", title="V1", channel="C", position=1),
            PlaylistItem(item_id="item2", video_id="vid2", title="V2", channel="C", position=2),
        ]
        mock_client.playlistItems().list().execute.return_value = {
            "items": [
                {
                    "id": item.item_id,
                    "snippet": {
                        "resourceId": {"videoId": item.video_id},
                        "title": item.title,
                        "videoOwnerChannelTitle": item.channel,
                    },
                }
                for item in mock_items
            ]
        }

        # Move vid0 to position 2 (forward move)
        new_order = ["vid1", "vid2", "vid0"]
        reorder_playlist_videos(mock_client, "PL123", new_order)

        # Should have called update
        mock_client.playlistItems().update.assert_called()


@pytest.mark.parametrize("content", [b"{}", b"unavailable"])
def test_unrecognized_http_error_without_details(content: bytes) -> None:
    exc = HttpError(MagicMock(status=409, reason="Conflict"), content)
    error = classify_error(exc)
    assert error.category is ErrorCategory.UNKNOWN
    assert error.status_code == 409 and error.reason is None
    assert not error.retryable and "Conflict" in error.message


def test_create_playlist_exhausts_rate_limit_retries(
    mock_youtube_client: MagicMock, rate_limit_error: HttpError, capsys: pytest.CaptureFixture[str]
) -> None:
    execute = mock_youtube_client.playlists().insert().execute
    execute.side_effect = rate_limit_error
    with patch("ytrix.api.time.sleep") as sleep, pytest.raises(HttpError) as raised:
        create_playlist(mock_youtube_client, "New")
    assert raised.value is rate_limit_error
    assert execute.call_count == 10 and sleep.call_count == 9
    stderr = " ".join(capsys.readouterr().err.split())
    assert "Retry 1 (create_playlist)" in stderr
    assert "Retry 9 (create_playlist)" in stderr
    assert "waiting 5.0m" in stderr


def test_reorder_across_pages_skips_unknown_video(mock_youtube_client) -> None:
    items = mock_youtube_client.playlistItems()
    items.list().execute.side_effect = [
        {
            "items": [{"id": "a", "snippet": {"resourceId": {"videoId": "first"}}}],
            "nextPageToken": "next",
        },
        {"items": [{"id": "b", "snippet": {"resourceId": {"videoId": "second"}}}]},
    ]
    reorder_playlist_videos(mock_youtube_client, "PL123", ["missing", "first"])
    assert items.list.call_args.kwargs["pageToken"] == "next"
    items.update.assert_called_once_with(
        part="snippet",
        body={
            "id": "a",
            "snippet": {
                "playlistId": "PL123",
                "position": 1,
                "resourceId": {"kind": "youtube#video", "videoId": "first"},
            },
        },
    )


@pytest.mark.parametrize(
    ("write", "resource", "args"),
    [
        (create_playlist, "playlists", ("New",)),
        (add_video_to_playlist, "playlistItems", ("PL1", "vid")),
    ],
)
@pytest.mark.parametrize("timeout", [True, False])
def test_insert_does_not_retry_uncertain_result(
    mock_youtube_client: MagicMock,
    server_error: HttpError,
    timeout: bool,
    write: Callable[..., str],
    resource: str,
    args: tuple[str, ...],
) -> None:
    execute = getattr(mock_youtube_client, resource)().insert().execute
    exc = TimeoutError() if timeout else server_error
    execute.side_effect = [exc, {"id": "duplicate"}]
    with patch("ytrix.api.time.sleep"), pytest.raises(type(exc)):
        write(mock_youtube_client, *args)
    execute.assert_called_once_with()
