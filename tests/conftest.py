"""Shared pytest fixtures for ytrix tests.

The autouse fixtures keep every test hermetic: HOME points at a temporary
directory, module-level state is reset, and neither the OAuth browser flow nor
the network can be reached. Tests marked ``integration`` keep network access.
"""

import json
import os
import socket
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

# ytrix reads proxy settings at import time, so neutralise them before importing it.
# Empty values also stop python-dotenv from filling them in from a local .env file.
for _name in (
    "WEBSHARE_PROXY_USER",
    "WEBSHARE_PROXY_PASS",
    "WEBSHARE_DOMAIN_NAME",
    "WEBSHARE_PROXY_PORT",
):
    os.environ[_name] = ""

import pytest  # noqa: E402
from google_auth_oauthlib.flow import InstalledAppFlow  # noqa: E402
from googleapiclient.errors import HttpError  # noqa: E402

from ytrix import api, extractor, gcptrix, info, projects, quota  # noqa: E402

# --- Isolation (autouse) ---


@pytest.fixture(autouse=True)
def isolated_home(tmp_path_factory: pytest.TempPathFactory, monkeypatch: Any) -> Path:
    """Point HOME at an empty directory so tests never touch the real ~/.ytrix."""
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    return home


@pytest.fixture(autouse=True)
def reset_module_state(monkeypatch: Any) -> None:
    """Give each test fresh module-level singletons, restored afterwards."""
    monkeypatch.setattr(projects, "_manager", None)
    monkeypatch.setattr(quota, "_tracker", quota.QuotaTracker())
    monkeypatch.setattr(api, "_throttler", api.Throttler(delay_ms=0))
    ytdlp_throttler = info.Throttler(delay_ms=0)
    monkeypatch.setattr(info, "_ytdlp_throttler", ytdlp_throttler)
    monkeypatch.setattr(extractor, "_ytdlp_throttler", ytdlp_throttler)
    monkeypatch.setattr(info, "_subtitle_throttler", info.Throttler(delay_ms=0))
    monkeypatch.setattr(info, "_rate_limit_config", info.YtdlpRateLimitConfig())
    monkeypatch.setattr(gcptrix, "_verbose", False)


@pytest.fixture(autouse=True)
def no_external_access(request: pytest.FixtureRequest, monkeypatch: Any) -> None:
    """Fail loudly instead of opening an OAuth browser tab or a network connection."""
    if request.node.get_closest_marker("integration"):
        return

    def blocked(*_args: Any, **_kwargs: Any) -> Any:
        pytest.fail("Test tried to reach an external service")

    monkeypatch.setattr(InstalledAppFlow, "run_local_server", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)


# --- HTTP Error Fixtures ---


def make_http_error(status: int, reason: str = "unknown") -> HttpError:
    """Create a mock HttpError with the given status and reason.

    Args:
        status: HTTP status code (e.g., 400, 403, 404, 429, 500)
        reason: Error reason string (e.g., "quotaExceeded", "rateLimitExceeded")

    Returns:
        HttpError with mocked response and content
    """
    resp = MagicMock()
    resp.status = status
    resp.reason = f"Error: {reason}"
    content = json.dumps({"error": {"errors": [{"reason": reason}]}}).encode()
    return HttpError(resp, content, uri="https://www.googleapis.com/youtube/v3/test")


@pytest.fixture
def quota_exceeded_error() -> HttpError:
    """Create a 403 quotaExceeded error."""
    return make_http_error(403, "quotaExceeded")


@pytest.fixture
def rate_limit_error() -> HttpError:
    """Create a 429 rateLimitExceeded error."""
    return make_http_error(429, "rateLimitExceeded")


@pytest.fixture
def not_found_error() -> HttpError:
    """Create a 404 playlistNotFound error."""
    return make_http_error(404, "playlistNotFound")


@pytest.fixture
def bad_request_error() -> HttpError:
    """Create a 400 badRequest error."""
    return make_http_error(400, "badRequest")


@pytest.fixture
def server_error() -> HttpError:
    """Create a 500 internalError error."""
    return make_http_error(500, "internalError")


# --- Mock Client Fixtures ---


@pytest.fixture
def mock_youtube_client() -> MagicMock:
    """Create a mock YouTube API client.

    Returns:
        MagicMock configured to simulate YouTube API Resource
    """
    client = MagicMock()

    # Setup common method chains
    client.playlists().list().execute.return_value = {"items": []}
    client.playlists().insert().execute.return_value = {"id": "PLnew123"}
    client.playlistItems().list().execute.return_value = {"items": []}
    client.playlistItems().insert().execute.return_value = {"id": "PLI123"}
    client.videos().list().execute.return_value = {"items": []}

    return client


# --- yt-dlp Fixtures ---


@pytest.fixture
def mock_ytdlp_info() -> dict[str, Any]:
    """Create a mock yt-dlp extract_info response for a video.

    Returns:
        Dict mimicking yt-dlp video info
    """
    return {
        "id": "dQw4w9WgXcQ",
        "title": "Test Video",
        "description": "Test description",
        "channel": "Test Channel",
        "uploader": "Test Channel",
        "duration": 120,
        "upload_date": "20240115",
        "view_count": 1000000,
        "like_count": 50000,
        "subtitles": {
            "en": [{"ext": "srt", "url": "https://example.com/en.srt"}],
        },
        "automatic_captions": {
            "de": [{"ext": "vtt", "url": "https://example.com/de.vtt"}],
        },
    }


@pytest.fixture
def mock_ytdlp_playlist_info() -> dict[str, Any]:
    """Create a mock yt-dlp extract_info response for a playlist.

    Returns:
        Dict mimicking yt-dlp playlist info
    """
    return {
        "id": "PLtest123",
        "title": "Test Playlist",
        "description": "Test playlist description",
        "uploader": "Test Channel",
        "entries": [
            {
                "id": "vid1",
                "title": "Video 1",
                "channel": "Channel 1",
                "duration": 60,
                "upload_date": "20240101",
            },
            {
                "id": "vid2",
                "title": "Video 2",
                "channel": "Channel 2",
                "duration": 90,
                "upload_date": "20240102",
            },
        ],
    }


# --- Sample Data Fixtures ---


@pytest.fixture
def sample_playlist_data() -> dict[str, Any]:
    """Sample playlist data as returned by YouTube API.

    Returns:
        Dict matching YouTube API playlist response format
    """
    return {
        "id": "PL123abc",
        "snippet": {
            "title": "Sample Playlist",
            "description": "A sample playlist for testing",
            "channelId": "UC123",
            "channelTitle": "Test Channel",
        },
        "status": {"privacyStatus": "public"},
        "contentDetails": {"itemCount": 5},
    }


@pytest.fixture
def sample_video_data() -> dict[str, Any]:
    """Sample video data as returned by YouTube API.

    Returns:
        Dict matching YouTube API video response format
    """
    return {
        "id": "abc123xyz",
        "snippet": {
            "title": "Sample Video",
            "description": "A sample video for testing",
            "channelId": "UC123",
            "channelTitle": "Test Channel",
            "publishedAt": "2024-01-15T10:00:00Z",
        },
        "contentDetails": {"duration": "PT2M30S"},
        "statistics": {"viewCount": "1000", "likeCount": "100"},
    }
