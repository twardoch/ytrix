"""YouTube API client with OAuth2 authentication."""
# this_file: ytrix/api.py

import json
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from enum import Enum, auto
from typing import Any

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import Resource
from googleapiclient.errors import HttpError
from rich.console import Console
from rich.panel import Panel
from rich.text import Text
from tenacity import (
    RetryCallState,
    Retrying,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

from ytrix.auth import load_credentials
from ytrix.config import Config, get_token_path
from ytrix.logging import logger
from ytrix.models import Playlist, Video
from ytrix.projects import build_youtube_client
from ytrix.quota import get_time_until_reset, record_quota

console = Console(stderr=True)


class ErrorCategory(Enum):
    """Categories for API errors to determine handling strategy."""

    RATE_LIMITED = auto()  # 429 - retry with backoff
    QUOTA_EXCEEDED = auto()  # 403 quotaExceeded - stop, wait until midnight PT
    NOT_FOUND = auto()  # 404 - skip item, continue batch
    PERMISSION_DENIED = auto()  # 403 (not quota) - skip item, continue
    INVALID_REQUEST = auto()  # 400 - skip item, log error
    SERVER_ERROR = auto()  # 5xx - retry with backoff
    NETWORK_ERROR = auto()  # Connection errors - retry with backoff
    UNKNOWN = auto()  # Unexpected errors - log and decide based on context


class BatchAction(Enum):
    """Actions for batch operation error handling."""

    SKIP_CURRENT = auto()  # Skip current item, continue batch
    STOP_ALL = auto()  # Stop entire batch


@dataclass
class APIError:
    """Structured API error with handling guidance."""

    category: ErrorCategory
    message: str
    retryable: bool
    user_action: str
    status_code: int | None = None
    reason: str | None = None
    location: str | None = None

    def __str__(self) -> str:
        """Include the error category in the message."""
        return f"{self.category.name}: {self.message}"


def classify_error(exc: BaseException) -> APIError:
    """Classify an exception into an APIError with handling guidance.

    Args:
        exc: The exception to classify

    Returns:
        APIError with category, retryability, and user action guidance
    """
    if isinstance(exc, HttpError):
        status = exc.resp.status
        reason = exc.reason or ""

        # Parse error details from response
        error_reason = location = None
        try:
            match json.loads(exc.content):
                case {"error": {"errors": [dict() as detail]}}:
                    error_reason = detail.get("reason")
                    location = detail.get("location")
        except (json.JSONDecodeError, UnicodeDecodeError):
            pass

        # 429 Rate Limit
        if status == 429:
            return APIError(
                category=ErrorCategory.RATE_LIMITED,
                message="Rate limit exceeded. Slowing down requests.",
                retryable=True,
                user_action="Wait a moment. Requests will automatically retry.",
                status_code=status,
                reason=error_reason,
            )

        # 403 Quota Exceeded vs Permission Denied
        if status == 403:
            if error_reason == "quotaExceeded":
                reset_time = get_time_until_reset()
                return APIError(
                    category=ErrorCategory.QUOTA_EXCEEDED,
                    message=f"Daily quota exceeded. Resets in {reset_time} (midnight PT).",
                    retryable=False,
                    user_action="Wait until midnight PT or use --project to switch projects.",
                    status_code=status,
                    reason=error_reason,
                )
            return APIError(
                category=ErrorCategory.PERMISSION_DENIED,
                message=f"Permission denied: {reason}",
                retryable=False,
                user_action="Check playlist ownership or "
                "re-authenticate with 'ytrix projects_auth'.",
                status_code=status,
                reason=error_reason,
            )

        # 404 Not Found
        if status == 404:
            return APIError(
                category=ErrorCategory.NOT_FOUND,
                message=f"Resource not found: {reason}",
                retryable=False,
                user_action="Check if the video/playlist exists and is not deleted.",
                status_code=status,
                reason=error_reason,
            )

        # 400 Bad Request
        if status == 400:
            return APIError(
                category=ErrorCategory.INVALID_REQUEST,
                message=f"Invalid request: {reason}",
                retryable=False,
                user_action="Check input data. Video may be unavailable or restricted.",
                status_code=status,
                reason=error_reason,
                location=location,
            )

        # 5xx Server Error
        if status >= 500:
            return APIError(
                category=ErrorCategory.SERVER_ERROR,
                message=f"YouTube server error ({status}): {reason}",
                retryable=True,
                user_action="Server issue. Requests will automatically retry.",
                status_code=status,
                reason=error_reason,
            )

        # Other HTTP errors
        return APIError(
            category=ErrorCategory.UNKNOWN,
            message=f"HTTP error {status}: {reason}",
            retryable=False,
            user_action="Unexpected error. Check logs for details.",
            status_code=status,
            reason=error_reason,
        )

    # Network/connection errors
    if isinstance(exc, (ConnectionError, TimeoutError, OSError)):
        return APIError(
            category=ErrorCategory.NETWORK_ERROR,
            message=f"Network error: {exc}",
            retryable=True,
            user_action="Check internet connection. Requests will retry.",
        )

    # Unknown errors
    return APIError(
        category=ErrorCategory.UNKNOWN,
        message=str(exc),
        retryable=False,
        user_action="Unexpected error. Check logs for details.",
    )


# Color mapping for error categories
_ERROR_COLORS: dict[ErrorCategory, str] = {
    ErrorCategory.RATE_LIMITED: "yellow",
    ErrorCategory.QUOTA_EXCEEDED: "red",
    ErrorCategory.NOT_FOUND: "dim",
    ErrorCategory.PERMISSION_DENIED: "red",
    ErrorCategory.INVALID_REQUEST: "yellow",
    ErrorCategory.SERVER_ERROR: "yellow",
    ErrorCategory.NETWORK_ERROR: "yellow",
    ErrorCategory.UNKNOWN: "red",
}


def display_error(error: APIError, show_action: bool = True) -> None:
    """Display an API error with a Rich panel.

    Args:
        error: The APIError to display
        show_action: Whether to show the user action hint (default: True)
    """
    color = _ERROR_COLORS.get(error.category, "red")
    title = f"[bold {color}]{error.category.name}[/bold {color}]"

    content = Text()
    content.append(error.message, style=color)

    if show_action and error.user_action:
        content.append("\n\n")
        content.append("→ ", style="dim")
        content.append(error.user_action, style="dim italic")

    if error.retryable:
        content.append("\n")
        content.append("(will retry automatically)", style="dim")

    panel = Panel(content, title=title, border_style=color, padding=(0, 1))
    console.print(panel)


def _log_retry_attempt(retry_state: RetryCallState) -> None:
    """Log retry attempts with user-friendly messages.

    Used as a `before_sleep` callback for tenacity retry decorator.
    """
    # retry_if_exception only schedules sleep after a failed attempt.
    assert retry_state.outcome is not None
    exc = retry_state.outcome.exception()
    assert exc is not None

    attempt = retry_state.attempt_number
    assert retry_state.next_action is not None
    next_wait = retry_state.next_action.sleep

    # Get the function name being retried
    fn_name = getattr(retry_state.fn, "__name__", "unknown")

    api_error = classify_error(exc)
    color = _ERROR_COLORS.get(api_error.category, "yellow")

    # Format wait time nicely
    wait_str = f"{next_wait / 60:.1f}m" if next_wait >= 60 else f"{next_wait:.0f}s"

    msg = (
        f"[{color}]Retry {attempt} ({fn_name})[/{color}]: {api_error.message} → waiting {wait_str}"
    )
    console.print(msg)


class BatchOperationHandler:
    """Handle errors during batch operations with graceful recovery.

    Tracks consecutive errors and determines whether to continue, skip, or stop
    the batch based on error types.

    Usage:
        handler = BatchOperationHandler()
        for task in tasks:
            try:
                process(task)
                handler.on_success()
            except Exception as e:
                action = handler.handle_error(task.id, e)
                if action == BatchAction.STOP_ALL:
                    break
                elif action == BatchAction.SKIP_CURRENT:
                    continue
    """

    def __init__(self, max_consecutive_errors: int = 3) -> None:
        """Initialize handler.

        Args:
            max_consecutive_errors: Stop batch after this many errors in a row
        """
        self.max_consecutive_errors = max_consecutive_errors
        self.consecutive_errors = 0
        self.last_error: APIError | None = None

    def on_success(self) -> None:
        """Call after successful operation to reset consecutive error counter."""
        self.consecutive_errors = 0

    def handle_error(self, task_id: str, exc: BaseException) -> BatchAction:
        """Determine action for batch operation error.

        Args:
            task_id: Identifier for the current task (for logging)
            exc: The exception that occurred

        Returns:
            BatchAction indicating how to proceed
        """
        api_error = classify_error(exc)
        self.last_error = api_error
        self.consecutive_errors += 1

        # Quota exceeded: must stop, cannot continue
        if api_error.category == ErrorCategory.QUOTA_EXCEEDED:
            self._show_pause_message(api_error, "Quota exhausted")
            return BatchAction.STOP_ALL

        # Rate limited after retries exhausted: stop to avoid further issues
        if api_error.category == ErrorCategory.RATE_LIMITED:
            if self.consecutive_errors >= self.max_consecutive_errors:
                self._show_pause_message(api_error, "Rate limits persisting")
                return BatchAction.STOP_ALL
            logger.warning("Task {} rate limited, skipping", task_id)
            return BatchAction.SKIP_CURRENT

        # Not found / invalid: skip this item, continue batch
        if api_error.category in (ErrorCategory.NOT_FOUND, ErrorCategory.INVALID_REQUEST):
            logger.info("Task {} skipped: {}", task_id, api_error.message)
            return BatchAction.SKIP_CURRENT

        # Permission denied: skip but warn
        if api_error.category == ErrorCategory.PERMISSION_DENIED:
            logger.warning("Task {} permission denied: {}", task_id, api_error.message)
            return BatchAction.SKIP_CURRENT

        # Server/network errors after retries: check consecutive count
        if self.consecutive_errors >= self.max_consecutive_errors:
            self._show_pause_message(api_error, "Too many consecutive errors")
            return BatchAction.STOP_ALL

        logger.warning("Task {} failed: {}", task_id, api_error.message)
        return BatchAction.SKIP_CURRENT

    def _show_pause_message(self, error: APIError, reason: str) -> None:
        """Display batch pause message to user."""
        content = Text()
        content.append(f"Reason: {reason}\n\n", style="yellow")
        content.append(f"Error: {error.message}\n\n", style="dim")
        content.append("To resume later: ", style="dim")
        content.append("ytrix plists2mlists <file> --resume", style="bold")
        content.append(" (repeat --project if you used it)", style="dim")

        panel = Panel(
            content,
            title="[yellow]Batch Operation Paused[/yellow]",
            border_style="yellow",
            padding=(0, 1),
        )
        console.print(panel)


class Throttler:
    """Enforces minimum delay between API write operations.

    This helps avoid 429 RATE_LIMIT_EXCEEDED errors by pacing requests.

    Usage:
        throttler = Throttler(delay_ms=200)
        throttler.wait()  # Call before each API write operation
    """

    def __init__(self, delay_ms: int = 200) -> None:
        """Initialize throttler.

        Args:
            delay_ms: Minimum milliseconds between calls (default: 200ms)
        """
        self._delay_ms = delay_ms
        self._last_call: float = 0.0

    @property
    def delay_ms(self) -> int:
        """Current delay in milliseconds."""
        return self._delay_ms

    @delay_ms.setter
    def delay_ms(self, value: int) -> None:
        """Set delay in milliseconds."""
        self._delay_ms = max(0, value)

    def wait(self) -> None:
        """Wait if needed to maintain minimum delay between calls."""
        if self._delay_ms <= 0:
            return

        now = time.monotonic()
        elapsed_ms = (now - self._last_call) * 1000

        if elapsed_ms < self._delay_ms:
            sleep_ms = self._delay_ms - elapsed_ms
            time.sleep(sleep_ms / 1000)

        self._last_call = time.monotonic()

    def increase_delay(self, factor: float = 2.0, max_ms: int = 5000) -> None:
        """Increase delay (e.g., after hitting rate limit)."""
        self._delay_ms = min(int(self._delay_ms * factor), max_ms)
        logger.warning("Increased throttle delay to {}ms", self._delay_ms)


# Global throttler instance (can be configured via set_throttle_delay)
_throttler = Throttler(delay_ms=200)


def set_throttle_delay(delay_ms: int) -> None:
    """Set the global throttle delay for API write operations.

    Args:
        delay_ms: Minimum milliseconds between API calls (0 to disable)
    """
    _throttler.delay_ms = delay_ms
    logger.debug("Throttle delay set to {}ms", delay_ms)


def get_throttle_delay() -> int:
    """Get current throttle delay in milliseconds."""
    return _throttler.delay_ms


def _is_retryable_error(exc: BaseException, *, insert: bool = False) -> bool:
    """Check if an HTTP error is retryable using classify_error.

    Returns True for:
    - 429 RATE_LIMIT_EXCEEDED (per-minute rate limit, retryable)
    - 5xx server and network errors, except on non-idempotent inserts

    Returns False for:
    - 403 quotaExceeded (daily quota, NOT retryable until midnight PT)
    - Other client errors (not retryable)
    """
    api_error = classify_error(exc)

    # Log the error with appropriate level
    if api_error.category == ErrorCategory.QUOTA_EXCEEDED:
        logger.error("{}. {}", api_error.message, api_error.user_action)
    elif api_error.category == ErrorCategory.RATE_LIMITED:
        logger.warning("{}. {}", api_error.message, api_error.user_action)
        _throttler.increase_delay()  # Slow down future requests
    elif api_error.retryable:
        # A lost response can hide a successful insert.
        if insert:
            return False
        logger.warning("{} (will retry)", api_error.message)

    return api_error.retryable


# Retry decorator for API calls: 10 attempts, exponential backoff 2-300s with jitter
# Increased from 5 attempts/60s max to handle sustained rate limits better
_retry = Retrying(
    retry=retry_if_exception(_is_retryable_error),
    stop=stop_after_attempt(10),
    wait=wait_exponential_jitter(initial=2, max=300, jitter=5),
    before_sleep=_log_retry_attempt,
    reraise=True,
)
api_retry = _retry.wraps
_insert_retry = _retry.copy(
    retry=retry_if_exception(lambda exc: _is_retryable_error(exc, insert=True))
).wraps


def get_credentials(config: Config) -> Credentials:
    """Get or refresh OAuth2 credentials."""
    return load_credentials(get_token_path(), config.oauth)


def get_youtube_client(config: Config) -> Resource:
    """Get authenticated YouTube API client."""
    return build_youtube_client(get_credentials(config))


def create_playlist_raw(
    client: Resource, title: str, description: str = "", privacy: str = "public"
) -> str:
    """Create playlist without retry decorator. Use for manual retry with project rotation."""
    _throttler.wait()
    body = {
        "snippet": {"title": title, "description": description},
        "status": {"privacyStatus": privacy},
    }
    response = client.playlists().insert(part="snippet,status", body=body).execute()
    record_quota("playlists.insert")
    playlist_id: str = response["id"]
    return playlist_id


@_insert_retry
def create_playlist(
    client: Resource, title: str, description: str = "", privacy: str = "public"
) -> str:
    """Create a new playlist and return its ID. (50 quota units)."""
    return create_playlist_raw(client, title, description, privacy)


@api_retry
def update_playlist(
    client: Resource,
    playlist_id: str,
    title: str | None = None,
    description: str | None = None,
    privacy: str | None = None,
) -> None:
    """Update playlist metadata. (51 quota units: 1 list + 50 update)."""
    _throttler.wait()
    # First get current data
    current = client.playlists().list(part="snippet,status", id=playlist_id).execute()
    if not current["items"]:
        raise ValueError(f"Playlist not found: {playlist_id}")

    item = current["items"][0]
    body: dict[str, Any] = {"id": playlist_id, "snippet": item["snippet"], "status": item["status"]}

    if title is not None:
        body["snippet"]["title"] = title
    if description is not None:
        body["snippet"]["description"] = description
    if privacy is not None:
        body["status"]["privacyStatus"] = privacy

    client.playlists().update(part="snippet,status", body=body).execute()
    record_quota("playlists.list")  # list call
    record_quota("playlists.update")  # update call


def add_video_to_playlist_raw(client: Resource, playlist_id: str, video_id: str) -> str:
    """Add video without retry decorator. Use for manual retry with project rotation."""
    _throttler.wait()
    body = {
        "snippet": {
            "playlistId": playlist_id,
            "resourceId": {"kind": "youtube#video", "videoId": video_id},
        }
    }
    response = client.playlistItems().insert(part="snippet", body=body).execute()
    record_quota("playlistItems.insert")
    item_id: str = response["id"]
    return item_id


@_insert_retry
def add_video_to_playlist(client: Resource, playlist_id: str, video_id: str) -> str:
    """Add video to playlist and return playlistItem ID. (50 quota units)."""
    return add_video_to_playlist_raw(client, playlist_id, video_id)


@api_retry
def remove_video_from_playlist(client: Resource, playlist_item_id: str) -> None:
    """Remove video from playlist by playlistItem ID. (50 quota units)."""
    _throttler.wait()
    client.playlistItems().delete(id=playlist_item_id).execute()
    record_quota("playlistItems.delete")


def list_my_playlists(client: Resource, channel_id: str | None = None) -> list[Playlist]:
    """List playlists for the given channel or, by default, the authenticated owner."""
    owner = {"mine": True} if channel_id is None else {"channelId": channel_id}
    playlists = []
    page_token = None

    while True:
        response = (
            client.playlists()
            .list(
                part="snippet,status",
                **owner,
                maxResults=50,
                pageToken=page_token,
            )
            .execute()
        )
        record_quota("playlists.list")

        for item in response["items"]:
            playlists.append(
                Playlist(
                    id=item["id"],
                    title=item["snippet"]["title"],
                    description=item["snippet"].get("description", ""),
                    privacy=item["status"]["privacyStatus"],
                )
            )

        page_token = response.get("nextPageToken")
        if not page_token:
            break

    return playlists


@dataclass
class PlaylistItem:
    """Playlist item with its API ID for updates."""

    item_id: str  # playlistItem ID (for API updates)
    video_id: str
    title: str
    channel: str
    position: int


def get_playlist_items(client: Resource, playlist_id: str) -> list[PlaylistItem]:
    """Get all playlist items with their API IDs for reordering."""
    items = []
    page_token = None
    position = 0

    while True:
        response = (
            client.playlistItems()
            .list(
                part="snippet,contentDetails",
                playlistId=playlist_id,
                maxResults=50,
                pageToken=page_token,
            )
            .execute()
        )
        record_quota("playlistItems.list")

        for item in response["items"]:
            snippet = item["snippet"]
            items.append(
                PlaylistItem(
                    item_id=item["id"],
                    video_id=snippet["resourceId"]["videoId"],
                    title=snippet.get("title", ""),
                    channel=snippet.get("videoOwnerChannelTitle", ""),
                    position=position,
                )
            )
            position += 1

        page_token = response.get("nextPageToken")
        if not page_token:
            break

    return items


def get_playlist_videos(client: Resource, playlist_id: str) -> list[Video]:
    """Get all videos in a playlist."""
    items = get_playlist_items(client, playlist_id)
    return [
        Video(
            id=item.video_id,
            title=item.title,
            channel=item.channel,
            position=item.position,
        )
        for item in items
    ]


def get_playlist_with_videos(client: Resource, playlist_id: str) -> Playlist:
    """Get playlist with all its videos."""
    # Get playlist metadata
    response = client.playlists().list(part="snippet,status", id=playlist_id).execute()
    record_quota("playlists.list")
    if not response["items"]:
        raise ValueError(f"Playlist not found: {playlist_id}")

    item = response["items"][0]
    videos = get_playlist_videos(client, playlist_id)

    return Playlist(
        id=playlist_id,
        title=item["snippet"]["title"],
        description=item["snippet"].get("description", ""),
        privacy=item["status"]["privacyStatus"],
        videos=videos,
    )


def update_playlist_item_position(
    client: Resource,
    playlist_id: str,
    item_id: str,
    video_id: str,
    new_position: int,
) -> None:
    """Move a playlist item to a new position. (50 quota units)."""
    _throttler.wait()
    body = {
        "id": item_id,
        "snippet": {
            "playlistId": playlist_id,
            "resourceId": {"kind": "youtube#video", "videoId": video_id},
            "position": new_position,
        },
    }
    client.playlistItems().update(part="snippet", body=body).execute()
    record_quota("playlistItems.update")


def reorder_playlist_videos(client: Resource, playlist_id: str, new_video_order: list[str]) -> None:
    """Reorder playlist videos to match the given order.

    Args:
        client: YouTube API client
        playlist_id: Playlist to reorder
        new_video_order: List of video IDs in desired order
    """
    current_items = get_playlist_items(client, playlist_id)
    by_video: defaultdict[str, deque[PlaylistItem]] = defaultdict(deque)
    for item in current_items:
        by_video[item.video_id].append(item)

    for target_pos, video_id in enumerate(new_video_order):
        if not by_video[video_id]:
            continue
        item = by_video[video_id].popleft()
        position = current_items.index(item)
        if position != target_pos:
            update_playlist_item_position(client, playlist_id, item.item_id, video_id, target_pos)
            current_items.insert(target_pos, current_items.pop(position))
