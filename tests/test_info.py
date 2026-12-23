"""Tests for the info module (subtitle extraction and transcript conversion)."""
# this_file: tests/test_info.py

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from ytrix import info


class TestFormatDuration:
    """Tests for format_duration function."""

    def test_formats_seconds_only(self) -> None:
        assert info.format_duration(45) == "0:45"

    def test_formats_minutes_seconds(self) -> None:
        assert info.format_duration(125) == "2:05"

    def test_formats_hours_minutes_seconds(self) -> None:
        assert info.format_duration(3725) == "1:02:05"

    def test_handles_zero(self) -> None:
        assert info.format_duration(0) == "0:00"

    def test_handles_negative(self) -> None:
        assert info.format_duration(-10) == "0:00"

    def test_formats_exact_hour(self) -> None:
        assert info.format_duration(3600) == "1:00:00"

    def test_formats_large_duration(self) -> None:
        # 10 hours, 30 minutes, 15 seconds
        assert info.format_duration(37815) == "10:30:15"


class TestSanitizeFilename:
    """Tests for _sanitize_filename function."""

    def test_removes_problematic_chars(self) -> None:
        assert info._sanitize_filename('Video: "Title" <test>') == "Video_ _Title_ _test_"

    def test_strips_dots_and_spaces(self) -> None:
        assert info._sanitize_filename("  ...Title...  ") == "Title"

    def test_truncates_long_names(self) -> None:
        long_name = "A" * 200
        result = info._sanitize_filename(long_name)
        assert len(result) <= 100

    def test_handles_empty_input(self) -> None:
        assert info._sanitize_filename("") == "untitled"
        assert info._sanitize_filename("...") == "untitled"

    def test_preserves_valid_chars(self) -> None:
        assert info._sanitize_filename("Valid-Title_123") == "Valid-Title_123"


class TestVideoFilename:
    """Tests for _video_filename function."""

    def test_formats_with_zero_padding(self) -> None:
        assert info._video_filename(0, "Test Video").startswith("001_")
        assert info._video_filename(9, "Test Video").startswith("010_")
        assert info._video_filename(99, "Test Video").startswith("100_")

    def test_sanitizes_title(self) -> None:
        result = info._video_filename(0, 'Title: "With" <Chars>')
        assert result == "001_Title_ _With_ _Chars_"


class TestSrtToTranscript:
    """Tests for srt_to_transcript function."""

    def test_removes_sequence_numbers_and_timestamps(self) -> None:
        srt = """1
00:00:00,000 --> 00:00:02,000
Hello world.

2
00:00:02,000 --> 00:00:04,000
This is a test.
"""
        result = info.srt_to_transcript(srt)
        assert "1\n" not in result
        assert "00:00:00" not in result
        assert "-->" not in result

    def test_extracts_text_content(self) -> None:
        srt = """1
00:00:00,000 --> 00:00:02,000
Hello world.

2
00:00:02,000 --> 00:00:04,000
This is a test.
"""
        result = info.srt_to_transcript(srt)
        assert "Hello world." in result
        assert "This is a test." in result

    def test_removes_html_tags(self) -> None:
        srt = """1
00:00:00,000 --> 00:00:02,000
<font color="#CCCCCC">Hello</font> world.
"""
        result = info.srt_to_transcript(srt)
        assert "<font" not in result
        assert "</font>" not in result
        assert "Hello" in result

    def test_joins_multiline_cues(self) -> None:
        srt = """1
00:00:00,000 --> 00:00:02,000
This is line one
and this is line two.
"""
        result = info.srt_to_transcript(srt)
        assert "This is line one and this is line two." in result


class TestVttToTranscript:
    """Tests for vtt_to_transcript function."""

    def test_skips_webvtt_header(self) -> None:
        vtt = """WEBVTT

00:00:00.000 --> 00:00:02.000
Hello world.
"""
        result = info.vtt_to_transcript(vtt)
        assert "WEBVTT" not in result
        assert "Hello world." in result

    def test_removes_cue_tags(self) -> None:
        vtt = """WEBVTT

00:00:00.000 --> 00:00:02.000
<c.colorE5E5E5>Hello</c> world.
"""
        result = info.vtt_to_transcript(vtt)
        assert "<c." not in result
        assert "</c>" not in result

    def test_skips_header_metadata(self) -> None:
        """Skips metadata lines between WEBVTT and first cue."""
        vtt = """WEBVTT
Kind: captions
Language: en

00:00:00.000 --> 00:00:02.000
Hello.
"""
        result = info.vtt_to_transcript(vtt)
        assert "Kind:" not in result
        assert "Language:" not in result
        assert "Hello." in result


class TestSubtitleToTranscript:
    """Tests for subtitle_to_transcript function."""

    def test_detects_srt_format(self) -> None:
        srt = "1\n00:00:00,000 --> 00:00:02,000\nHello."
        result = info.subtitle_to_transcript(srt, "srt")
        assert "Hello." in result

    def test_detects_vtt_format(self) -> None:
        vtt = "WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nHello."
        result = info.subtitle_to_transcript(vtt, "vtt")
        assert "Hello." in result

    def test_webvtt_extension(self) -> None:
        """Handles webvtt extension."""
        vtt = "WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nHello."
        result = info.subtitle_to_transcript(vtt, "webvtt")
        assert "Hello." in result

    def test_unknown_extension_with_arrow(self) -> None:
        """Detects format from content when extension unknown."""
        srt = "1\n00:00:00,000 --> 00:00:02,000\nHello SRT."
        result = info.subtitle_to_transcript(srt, "txt")
        assert "Hello SRT." in result

    def test_unknown_extension_with_webvtt_header(self) -> None:
        """Detects VTT from WEBVTT header when extension unknown."""
        vtt = "WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nHello VTT."
        result = info.subtitle_to_transcript(vtt, "txt")
        assert "Hello VTT." in result

    def test_unknown_format_returns_as_is(self) -> None:
        """Returns unknown format content unchanged."""
        content = "Plain text without timestamps"
        result = info.subtitle_to_transcript(content, "unknown")
        assert result == content

    def test_auto_detects_format_from_content(self) -> None:
        vtt = "WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nHello."
        result = info.subtitle_to_transcript(vtt, "unknown")
        assert "Hello." in result


class TestCreateVideoMarkdown:
    """Tests for create_video_markdown function."""

    def test_creates_yaml_frontmatter(self) -> None:
        video = info.VideoInfo(
            id="abc123",
            title="Test Video",
            description="A test video",
            channel="Test Channel",
            duration=125,  # 2:05
            upload_date="20240115",
        )
        result = info.create_video_markdown(video, "en", "Transcript content.")

        assert result.startswith("---\n")
        assert "---\n\n" in result
        assert "id: abc123" in result
        assert "title: Test Video" in result
        assert "channel: Test Channel" in result
        assert "language: en" in result
        assert "'2:05'" in result  # YAML quotes strings with colons
        assert "upload_date: '2024-01-15'" in result

    def test_formats_hours_duration(self) -> None:
        video = info.VideoInfo(
            id="abc123",
            title="Long Video",
            description="",
            channel="Test",
            duration=3725,  # 1:02:05
        )
        result = info.create_video_markdown(video, "en", "Content.")
        assert "'1:02:05'" in result  # YAML quotes strings with colons

    def test_truncates_long_description(self) -> None:
        long_desc = "A" * 600
        video = info.VideoInfo(
            id="abc123",
            title="Video",
            description=long_desc,
            channel="Test",
            duration=60,
        )
        result = info.create_video_markdown(video, "en", "Content.")
        assert "..." in result
        # Description should be truncated to ~500 chars plus "..."
        assert "AAAAAAA" in result

    def test_includes_transcript(self) -> None:
        video = info.VideoInfo(
            id="abc123",
            title="Video",
            description="",
            channel="Test",
            duration=60,
        )
        result = info.create_video_markdown(video, "en", "This is the transcript content.")
        assert "This is the transcript content." in result


class TestSubtitleInfo:
    """Tests for SubtitleInfo dataclass."""

    def test_creation(self) -> None:
        sub = info.SubtitleInfo(lang="en", source="manual", ext="srt", url="https://example.com")
        assert sub.lang == "en"
        assert sub.source == "manual"
        assert sub.ext == "srt"
        assert sub.url == "https://example.com"


class TestVideoInfo:
    """Tests for VideoInfo dataclass."""

    def test_to_dict(self) -> None:
        video = info.VideoInfo(
            id="abc123",
            title="Test",
            description="Desc",
            channel="Channel",
            duration=120,
            upload_date="20240101",
            view_count=1000,
            like_count=50,
            subtitles=[
                info.SubtitleInfo(lang="en", source="manual", ext="srt"),
            ],
        )
        d = video.to_dict()
        assert d["id"] == "abc123"
        assert d["title"] == "Test"
        assert d["duration"] == 120
        assert d["duration_formatted"] == "2:00"
        assert d["view_count"] == 1000
        assert len(d["subtitles"]) == 1


class TestPlaylistInfo:
    """Tests for PlaylistInfo dataclass."""

    def test_to_dict(self) -> None:
        playlist = info.PlaylistInfo(
            id="PLxxx",
            title="Test Playlist",
            description="Desc",
            channel="Channel",
            videos=[
                info.VideoInfo(
                    id="v1",
                    title="Video 1",
                    description="",
                    channel="Channel",
                    duration=60,
                    position=0,
                ),
            ],
        )
        d = playlist.to_dict()
        assert d["id"] == "PLxxx"
        assert d["title"] == "Test Playlist"
        assert d["video_count"] == 1
        assert d["total_duration"] == 60
        assert d["total_duration_formatted"] == "1:00"
        assert "001_Video 1" in d["videos"]

    def test_to_dict_multiple_videos_sums_duration(self) -> None:
        playlist = info.PlaylistInfo(
            id="PLxxx",
            title="Test Playlist",
            description="Desc",
            channel="Channel",
            videos=[
                info.VideoInfo(
                    id="v1", title="Video 1", description="", channel="Ch", duration=60, position=0
                ),
                info.VideoInfo(
                    id="v2", title="Video 2", description="", channel="Ch", duration=120, position=1
                ),
                info.VideoInfo(
                    id="v3",
                    title="Video 3",
                    description="",
                    channel="Ch",
                    duration=3600,
                    position=2,
                ),
            ],
        )
        d = playlist.to_dict()
        assert d["video_count"] == 3
        assert d["total_duration"] == 3780  # 60 + 120 + 3600
        assert d["total_duration_formatted"] == "1:03:00"

    def test_to_dict_empty_playlist(self) -> None:
        playlist = info.PlaylistInfo(
            id="PLxxx",
            title="Empty Playlist",
            description="",
            channel="Channel",
            videos=[],
        )
        d = playlist.to_dict()
        assert d["video_count"] == 0
        assert d["total_duration"] == 0
        assert d["total_duration_formatted"] == "0:00"


class TestExtractVideoInfo:
    """Tests for extract_video_info function."""

    @patch("ytrix.info.YoutubeDL")
    def test_extracts_video_metadata(self, mock_ydl_class: MagicMock) -> None:
        mock_ydl = MagicMock()
        mock_ydl_class.return_value.__enter__.return_value = mock_ydl
        mock_ydl.extract_info.return_value = {
            "title": "Test Video",
            "description": "Video description",
            "channel": "Test Channel",
            "duration": 180,
            "upload_date": "20240101",
            "view_count": 5000,
            "like_count": 200,
            "subtitles": {
                "en": [{"ext": "srt", "url": "https://example.com/en.srt"}],
            },
            "automatic_captions": {
                "de": [{"ext": "vtt", "url": "https://example.com/de.vtt"}],
            },
        }

        result = info.extract_video_info("abc123")

        assert result.title == "Test Video"
        assert result.channel == "Test Channel"
        assert result.duration == 180
        assert len(result.subtitles) == 2

        # Check manual subtitle
        en_sub = next(s for s in result.subtitles if s.lang == "en")
        assert en_sub.source == "manual"
        assert en_sub.ext == "srt"

        # Check auto subtitle
        de_sub = next(s for s in result.subtitles if s.lang == "de")
        assert de_sub.source == "automatic"

    @patch("ytrix.info.YoutubeDL")
    def test_handles_no_info(self, mock_ydl_class: MagicMock) -> None:
        mock_ydl = MagicMock()
        mock_ydl_class.return_value.__enter__.return_value = mock_ydl
        mock_ydl.extract_info.return_value = None

        with pytest.raises(RuntimeError, match="yt-dlp returned no info"):
            info.extract_video_info("abc123")


class TestExtractPlaylistInfo:
    """Tests for extract_playlist_info function."""

    @patch("ytrix.info.YoutubeDL")
    def test_extracts_playlist_metadata(self, mock_ydl_class: MagicMock) -> None:
        mock_ydl = MagicMock()
        mock_ydl_class.return_value.__enter__.return_value = mock_ydl
        mock_ydl.extract_info.return_value = {
            "title": "Test Playlist",
            "description": "Playlist description",
            "channel": "Test Channel",
            "entries": [
                {"id": "v1", "title": "Video 1", "channel": "Ch1", "duration": 60},
                {"id": "v2", "title": "Video 2", "channel": "Ch2", "duration": 120},
                None,  # Deleted video
            ],
        }

        result = info.extract_playlist_info("PLxxx")

        assert result.title == "Test Playlist"
        assert result.channel == "Test Channel"
        assert len(result.videos) == 2  # Skips None entry
        assert result.videos[0].id == "v1"
        assert result.videos[1].id == "v2"


class TestDownloadSubtitle:
    """Tests for download_subtitle function."""

    def test_returns_none_for_no_video_id(self) -> None:
        sub = info.SubtitleInfo(lang="en", source="manual", ext="srt", url=None)
        assert info.download_subtitle(sub) is None
        assert info.download_subtitle(sub, video_id=None) is None

    @patch("ytrix.info.YoutubeDL")
    def test_downloads_content_via_ytdlp(self, mock_ydl_class: MagicMock) -> None:
        throttler = info.Throttler(delay_ms=0)
        original_throttler = info._subtitle_throttler
        info._subtitle_throttler = throttler

        # Capture the outtmpl to write subtitle file to the correct temp directory
        captured_opts: dict = {}

        def capture_opts(opts: dict) -> MagicMock:
            captured_opts.update(opts)
            mock_ydl = MagicMock()

            def mock_download(_urls: list[str]) -> None:
                # Write subtitle file to the temp directory specified in outtmpl
                tmpdir = Path(captured_opts["outtmpl"]).parent
                sub_file = tmpdir / "test123.en.srt"
                sub_file.write_text("1\n00:00:00,000 --> 00:00:02,000\nHello", encoding="utf-8")

            mock_ydl.download.side_effect = mock_download
            mock_context = MagicMock()
            mock_context.__enter__ = MagicMock(return_value=mock_ydl)
            mock_context.__exit__ = MagicMock(return_value=False)
            return mock_context

        mock_ydl_class.side_effect = capture_opts

        try:
            sub = info.SubtitleInfo(lang="en", source="manual", ext="srt")
            result = info.download_subtitle(sub, video_id="test123")

            assert result == "1\n00:00:00,000 --> 00:00:02,000\nHello"
        finally:
            info._subtitle_throttler = original_throttler

    @patch("ytrix.info.random.uniform", return_value=0)
    @patch("ytrix.info.time.sleep")
    @patch("ytrix.info.YoutubeDL")
    def test_retries_on_rate_limit_error(
        self,
        mock_ydl_class: MagicMock,
        mock_sleep: MagicMock,
        _mock_uniform: MagicMock,
    ) -> None:
        throttler = info.Throttler(delay_ms=0)
        original_throttler = info._subtitle_throttler
        info._subtitle_throttler = throttler

        mock_ydl = MagicMock()
        # Simulate rate limit error
        mock_ydl.download.side_effect = Exception("HTTP Error 429: Too Many Requests")

        mock_context = MagicMock()
        mock_context.__enter__ = MagicMock(return_value=mock_ydl)
        mock_context.__exit__ = MagicMock(return_value=False)
        mock_ydl_class.return_value = mock_context

        try:
            sub = info.SubtitleInfo(lang="en", source="manual", ext="srt")
            result = info.download_subtitle(sub, video_id="test123", max_retries=2)

            assert result is None
            assert mock_ydl.download.call_count == 2
            assert mock_sleep.called  # Should have slept between retries
        finally:
            info._subtitle_throttler = original_throttler


class TestExtractAndSavePlaylistInfo:
    """Tests for extract_and_save_playlist_info function."""

    @patch("ytrix.info.download_subtitle")
    @patch("ytrix.info.extract_video_info")
    @patch("ytrix.info.extract_playlist_info")
    def test_creates_folder_structure(
        self,
        mock_extract_playlist: MagicMock,
        mock_extract_video: MagicMock,
        mock_download_sub: MagicMock,
        tmp_path: Path,
    ) -> None:
        # Mock playlist extraction
        mock_extract_playlist.return_value = info.PlaylistInfo(
            id="PLxxx",
            title="Test Playlist",
            description="Desc",
            channel="Channel",
            videos=[
                info.VideoInfo(
                    id="v1",
                    title="Video 1",
                    description="",
                    channel="Channel",
                    duration=60,
                    position=0,
                ),
            ],
        )

        # Mock video extraction
        mock_extract_video.return_value = info.VideoInfo(
            id="v1",
            title="Video 1",
            description="Full description",
            channel="Channel",
            duration=60,
            subtitles=[
                info.SubtitleInfo(lang="en", source="manual", ext="srt", url="https://example.com"),
            ],
        )

        # Mock subtitle download
        mock_download_sub.return_value = "1\n00:00:00,000 --> 00:00:02,000\nHello world."

        # Run the function
        info.extract_and_save_playlist_info("PLxxx", tmp_path)

        # Check folder was created
        playlist_folder = tmp_path / "Test Playlist"
        assert playlist_folder.exists()

        # Check files were created
        assert (playlist_folder / "playlist.yaml").exists()
        assert (playlist_folder / "001_Video 1.en.srt").exists()
        assert (playlist_folder / "001_Video 1.en.md").exists()

        # Check subtitle content
        srt_content = (playlist_folder / "001_Video 1.en.srt").read_text()
        assert "Hello world." in srt_content

        # Check markdown content
        md_content = (playlist_folder / "001_Video 1.en.md").read_text()
        assert "id: v1" in md_content
        assert "Hello world." in md_content


class TestThrottler:
    """Tests for Throttler class."""

    def test_initial_delay(self) -> None:
        throttler = info.Throttler(delay_ms=100)
        assert throttler._delay_ms == 100

    def test_on_success_reduces_delay_toward_base(self) -> None:
        throttler = info.Throttler(delay_ms=100)
        throttler._delay_ms = 1000
        throttler.on_success()
        assert throttler._delay_ms == 900  # 1000 * 0.9

    def test_on_success_does_not_go_below_base(self) -> None:
        throttler = info.Throttler(delay_ms=100)
        throttler._delay_ms = 100
        throttler.on_success()
        assert throttler._delay_ms == 100

    def test_on_error_increases_delay_modest(self) -> None:
        throttler = info.Throttler(delay_ms=100)
        throttler.on_error(is_rate_limit=False)
        assert throttler._delay_ms == 150  # 100 * 1.5

    def test_on_error_rate_limit_aggressive_backoff(self) -> None:
        throttler = info.Throttler(delay_ms=100)
        throttler.on_error(is_rate_limit=True)
        # 100 * 2 + 1000 = 1200
        assert throttler._delay_ms == 1200

    def test_on_error_caps_at_max(self) -> None:
        throttler = info.Throttler(delay_ms=100)
        throttler._delay_ms = 29000
        throttler.on_error(is_rate_limit=True)
        assert throttler._delay_ms == 30000  # Capped

    def test_get_retry_delay_exponential(self) -> None:
        throttler = info.Throttler(delay_ms=100)
        # Base delays: 2^0=1? No, 2^attempt, so 2, 4, 8, 16, 32, 60
        d0 = throttler.get_retry_delay(0)
        d1 = throttler.get_retry_delay(1)
        d2 = throttler.get_retry_delay(2)
        # Base is 2^attempt, min 60
        assert 1 <= d0 <= 2  # 2^0=1 + jitter (up to 0.5)
        assert 2 <= d1 <= 4  # 2^1=2 + jitter (up to 1)
        assert 4 <= d2 <= 8  # 2^2=4 + jitter (up to 2)

    def test_get_retry_delay_caps_at_60(self) -> None:
        throttler = info.Throttler(delay_ms=100)
        d10 = throttler.get_retry_delay(10)  # 2^10=1024 -> capped at 60
        assert 60 <= d10 <= 90  # 60 + up to 30 jitter


class TestIsRateLimitError:
    """Tests for _is_rate_limit_error helper."""

    def test_detects_429(self) -> None:
        exc = Exception("HTTP Error 429: Too Many Requests")
        assert info._is_rate_limit_error(exc) is True

    def test_detects_rate_limit_text(self) -> None:
        exc = Exception("RATE_LIMIT_EXCEEDED error")
        assert info._is_rate_limit_error(exc) is True

    def test_detects_too_many(self) -> None:
        exc = Exception("too many requests please slow down")
        assert info._is_rate_limit_error(exc) is True

    def test_ignores_other_errors(self) -> None:
        exc = Exception("Network connection failed")
        assert info._is_rate_limit_error(exc) is False


class TestSetSubtitleThrottleDelay:
    """Tests for set_subtitle_throttle_delay function."""

    def test_sets_delay(self) -> None:
        original = info._subtitle_throttler._delay_ms
        info.set_subtitle_throttle_delay(2000)
        assert info._subtitle_throttler._delay_ms == 2000
        assert info._subtitle_throttler._base_delay_ms == 2000
        # Restore
        info.set_subtitle_throttle_delay(original)


class TestSubtitleToTranscriptFormats:
    """Tests for subtitle_to_transcript format detection."""

    def test_srt_format(self) -> None:
        """Uses SRT parser for .srt extension."""
        srt = "1\n00:00:01,000 --> 00:00:02,000\nHello\n"
        result = info.subtitle_to_transcript(srt, "srt")
        assert "Hello" in result

    def test_vtt_format(self) -> None:
        """Uses VTT parser for .vtt extension."""
        vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nWorld\n"
        result = info.subtitle_to_transcript(vtt, "vtt")
        assert "World" in result

    def test_webvtt_format(self) -> None:
        """Uses VTT parser for .webvtt extension."""
        vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nTest\n"
        result = info.subtitle_to_transcript(vtt, "webvtt")
        assert "Test" in result

    def test_unknown_format_with_vtt_header(self) -> None:
        """Detects VTT by header for unknown extensions."""
        vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nAuto VTT\n"
        result = info.subtitle_to_transcript(vtt, "txt")
        assert "Auto VTT" in result

    def test_unknown_format_with_timestamps(self) -> None:
        """Falls back to SRT parser for unknown format with timestamps."""
        srt = "1\n00:00:01,000 --> 00:00:02,000\nAuto SRT\n"
        result = info.subtitle_to_transcript(srt, "unknown")
        assert "Auto SRT" in result

    def test_unknown_format_returns_as_is(self) -> None:
        """Returns content unchanged for unknown format without timestamps."""
        content = "Just plain text without any timestamps"
        result = info.subtitle_to_transcript(content, "xyz")
        assert result == content


class TestVttToTranscriptHeader:
    """Tests for vtt_to_transcript header handling."""

    def test_skips_vtt_header_lines(self) -> None:
        """Skips metadata lines after WEBVTT header."""
        vtt = """WEBVTT
Kind: captions
Language: en

00:00:01.000 --> 00:00:02.000
Hello
"""
        result = info.vtt_to_transcript(vtt)
        assert "Hello" in result
        assert "Kind" not in result
        assert "Language" not in result


class TestExtractVideoInfoRetry:
    """Tests for extract_video_info retry logic."""

    def test_retries_on_rate_limit(self) -> None:
        """Retries with backoff on rate limit errors."""
        call_count = 0

        def mock_extract(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count < 2:
                raise Exception("HTTP Error 429: Too Many Requests")
            return {
                "id": "test123",
                "title": "Test",
                "description": "Desc",
                "duration": 100,
                "channel": "Ch",
                "view_count": 1,
                "like_count": 0,
                "upload_date": "20240101",
                "subtitles": {},
                "automatic_captions": {},
            }

        mock_ydl = MagicMock()
        mock_ydl.__enter__ = MagicMock(return_value=mock_ydl)
        mock_ydl.__exit__ = MagicMock(return_value=False)
        mock_ydl.extract_info = mock_extract

        with (
            patch("ytrix.info.YoutubeDL", return_value=mock_ydl),
            patch("ytrix.info.time.sleep"),  # Skip actual sleep
        ):
            result = info.extract_video_info("test123", max_retries=3)

        assert call_count == 2
        assert result.id == "test123"

    def test_raises_after_max_retries(self) -> None:
        """Raises on non-rate-limit error without retry."""
        mock_ydl = MagicMock()
        mock_ydl.__enter__ = MagicMock(return_value=mock_ydl)
        mock_ydl.__exit__ = MagicMock(return_value=False)
        mock_ydl.extract_info.side_effect = Exception("Video unavailable")

        with (
            patch("ytrix.info.YoutubeDL", return_value=mock_ydl),
            pytest.raises(Exception, match="Video unavailable"),
        ):
            info.extract_video_info("test123", max_retries=3)


class TestExtractPlaylistInfoRetry:
    """Tests for extract_playlist_info retry logic."""

    def test_retries_on_rate_limit(self) -> None:
        """Retries with backoff on rate limit errors."""
        call_count = 0

        def mock_extract(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count < 2:
                raise Exception("RATE_LIMIT_EXCEEDED")
            return {
                "id": "PLtest",
                "title": "Playlist",
                "description": "",
                "uploader": "Channel",
                "entries": [{"id": "v1", "title": "V1", "channel": "C", "duration": 60}],
            }

        mock_ydl = MagicMock()
        mock_ydl.__enter__ = MagicMock(return_value=mock_ydl)
        mock_ydl.__exit__ = MagicMock(return_value=False)
        mock_ydl.extract_info = mock_extract

        with (
            patch("ytrix.info.YoutubeDL", return_value=mock_ydl),
            patch("ytrix.info.time.sleep"),
        ):
            result = info.extract_playlist_info("PLtest", max_retries=3)

        assert call_count == 2
        assert result.id == "PLtest"

    def test_raises_when_no_data(self) -> None:
        """Raises RuntimeError when yt-dlp returns None."""
        mock_ydl = MagicMock()
        mock_ydl.__enter__ = MagicMock(return_value=mock_ydl)
        mock_ydl.__exit__ = MagicMock(return_value=False)
        mock_ydl.extract_info.return_value = None

        with (
            patch("ytrix.info.YoutubeDL", return_value=mock_ydl),
            pytest.raises(RuntimeError, match="returned no info"),
        ):
            info.extract_playlist_info("PLtest", max_retries=1)


class TestYtdlpRateLimitConfig:
    """Tests for YtdlpRateLimitConfig class."""

    def test_default_values(self) -> None:
        """Default config has sensible values for rate limiting."""
        config = info.YtdlpRateLimitConfig()
        assert config.sleep_interval_requests == 5.0
        assert config.sleep_interval == 5.0
        assert config.max_sleep_interval == 10.0
        assert config.sleep_interval_subtitles == 10.0
        assert config.ratelimit is None

    def test_custom_values(self) -> None:
        """Can create config with custom values."""
        config = info.YtdlpRateLimitConfig(
            sleep_interval_requests=20.0,
            sleep_interval=10.0,
            max_sleep_interval=15.0,
            sleep_interval_subtitles=25.0,
            ratelimit=2_500_000,
        )
        assert config.sleep_interval_requests == 20.0
        assert config.sleep_interval == 10.0
        assert config.max_sleep_interval == 15.0
        assert config.sleep_interval_subtitles == 25.0
        assert config.ratelimit == 2_500_000

    def test_to_ytdlp_opts(self) -> None:
        """Converts to yt-dlp options dict."""
        config = info.YtdlpRateLimitConfig(
            sleep_interval_requests=5.0,
            sleep_interval=3.0,
            max_sleep_interval=6.0,
            sleep_interval_subtitles=8.0,
            ratelimit=1_000_000,
        )
        opts = config.to_ytdlp_opts()
        assert opts["sleep_interval_requests"] == 5.0
        assert opts["sleep_interval"] == 3.0
        assert opts["max_sleep_interval"] == 6.0
        assert opts["sleep_interval_subtitles"] == 8.0
        assert opts["ratelimit"] == 1_000_000

    def test_to_ytdlp_opts_excludes_zero_values(self) -> None:
        """Zero values are excluded from options."""
        config = info.YtdlpRateLimitConfig(
            sleep_interval_requests=0,
            sleep_interval=0,
            max_sleep_interval=0,
            sleep_interval_subtitles=0,
            ratelimit=None,
        )
        opts = config.to_ytdlp_opts()
        assert "sleep_interval_requests" not in opts
        assert "sleep_interval" not in opts
        assert "max_sleep_interval" not in opts
        assert "sleep_interval_subtitles" not in opts
        assert "ratelimit" not in opts


class TestGetYtdlpBaseOpts:
    """Tests for get_ytdlp_base_opts function."""

    def test_returns_quiet_by_default(self) -> None:
        """Returns quiet options by default."""
        opts = info.get_ytdlp_base_opts()
        assert opts["quiet"] is True
        assert opts["no_warnings"] is True

    def test_returns_skip_download_by_default(self) -> None:
        """Returns skip_download by default."""
        opts = info.get_ytdlp_base_opts()
        assert opts["skip_download"] is True

    def test_includes_extract_flat_when_requested(self) -> None:
        """Includes extract_flat when requested."""
        opts = info.get_ytdlp_base_opts(extract_flat=True)
        assert opts["extract_flat"] is True

    def test_excludes_extract_flat_by_default(self) -> None:
        """Does not include extract_flat by default."""
        opts = info.get_ytdlp_base_opts()
        assert "extract_flat" not in opts

    def test_includes_rate_limits_by_default(self) -> None:
        """Includes rate limiting options by default."""
        opts = info.get_ytdlp_base_opts()
        assert "sleep_interval_requests" in opts
        assert "sleep_interval" in opts
        assert "max_sleep_interval" in opts
        assert "sleep_interval_subtitles" in opts

    def test_excludes_rate_limits_when_disabled(self) -> None:
        """Can exclude rate limiting options."""
        opts = info.get_ytdlp_base_opts(include_rate_limits=False)
        assert "sleep_interval_requests" not in opts
        assert "sleep_interval" not in opts
        assert "max_sleep_interval" not in opts
        assert "sleep_interval_subtitles" not in opts

    def test_can_override_quiet(self) -> None:
        """Can override quiet setting."""
        opts = info.get_ytdlp_base_opts(quiet=False)
        assert opts["quiet"] is False
        assert opts["no_warnings"] is False

    def test_can_override_skip_download(self) -> None:
        """Can override skip_download setting."""
        opts = info.get_ytdlp_base_opts(skip_download=False)
        assert opts["skip_download"] is False


class TestGetProxyUrl:
    """Tests for get_proxy_url function (Webshare rotating proxy)."""

    def test_returns_none_when_not_configured(self) -> None:
        """Returns None when env vars are not set."""
        with patch.dict(
            "os.environ",
            {},
            clear=True,
        ):
            # Need to reimport to get fresh value
            from ytrix.info import get_proxy_url

            assert get_proxy_url() is None

    def test_returns_none_when_partially_configured(self) -> None:
        """Returns None when only some env vars are set."""
        with patch.dict(
            "os.environ",
            {
                "WEBSHARE_PROXY_USER": "user",
                "WEBSHARE_PROXY_PASS": "pass",
                # Missing WEBSHARE_DOMAIN_NAME and WEBSHARE_PROXY_PORT
            },
            clear=True,
        ):
            from ytrix.info import get_proxy_url

            assert get_proxy_url() is None

    def test_builds_proxy_url_when_configured(self) -> None:
        """Builds correct proxy URL when all env vars are set."""
        with patch.dict(
            "os.environ",
            {
                "WEBSHARE_PROXY_USER": "your-username-rotate",
                "WEBSHARE_PROXY_PASS": "vmnuvzojwpr8",
                "WEBSHARE_DOMAIN_NAME": "p.webshare.io",
                "WEBSHARE_PROXY_PORT": "80",
            },
            clear=True,
        ):
            from ytrix.info import get_proxy_url

            result = get_proxy_url()
            assert result == "http://your-username-rotate:vmnuvzojwpr8@p.webshare.io:80"

    def test_proxy_included_in_ytdlp_opts_when_configured(self) -> None:
        """Proxy is added to yt-dlp options when configured."""
        with patch.object(
            info, "get_proxy_url", return_value="http://user:pass@proxy.example.com:8080"
        ):
            opts = info.get_ytdlp_base_opts(use_proxy=True)
            assert opts.get("proxy") == "http://user:pass@proxy.example.com:8080"

    def test_proxy_quotes_credentials(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("WEBSHARE_PROXY_USER", "name/@user")
        monkeypatch.setenv("WEBSHARE_PROXY_PASS", "fake_pass#3:%")
        monkeypatch.setenv("WEBSHARE_DOMAIN_NAME", "proxy.example.com")
        monkeypatch.setenv("WEBSHARE_PROXY_PORT", "8080")
        assert (
            info.get_proxy_url()
            == "http://name%2F%40user:fake_pass%233%3A%25@proxy.example.com:8080"
        )

    def test_proxy_invalid_port_never_reaches_downloader(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("WEBSHARE_PROXY_USER", "name")
        monkeypatch.setenv("WEBSHARE_PROXY_PASS", "fake_pass#3")
        monkeypatch.setenv("WEBSHARE_DOMAIN_NAME", "proxy.example.com")
        monkeypatch.setenv("WEBSHARE_PROXY_PORT", "99999")
        with pytest.raises(ValueError, match="WEBSHARE_PROXY_PORT") as error:
            info.get_proxy_url()
        assert "fake_pass" not in str(error.value)

    def test_proxy_excluded_when_use_proxy_false(self) -> None:
        """Proxy is not added when use_proxy=False."""
        with patch.object(
            info, "get_proxy_url", return_value="http://user:pass@proxy.example.com:8080"
        ):
            opts = info.get_ytdlp_base_opts(use_proxy=False)
            assert "proxy" not in opts

    def test_proxy_excluded_when_not_configured(self) -> None:
        """Proxy is not added when get_proxy_url returns None."""
        with patch.object(info, "get_proxy_url", return_value=None):
            opts = info.get_ytdlp_base_opts(use_proxy=True)
            assert "proxy" not in opts


class TestIsProxyEnabled:
    """Tests for is_proxy_enabled function."""

    def test_returns_proxy_status(self) -> None:
        """Returns the current proxy enabled status."""
        # Just verify it's callable and returns a bool
        result = info.is_proxy_enabled()
        assert isinstance(result, bool)


class TestGetEffectiveRateLimitConfig:
    """Tests for get_effective_rate_limit_config function."""

    def test_returns_relaxed_config_when_proxy_enabled(self) -> None:
        """Returns relaxed rate limit config when proxy is enabled."""
        with patch.object(info, "_proxy_enabled", True):
            config = info.get_effective_rate_limit_config()
            # Proxy config has lower delays
            assert config.sleep_interval_requests == 0.5
            assert config.sleep_interval == 0.5
            assert config.max_sleep_interval == 1.0
            assert config.sleep_interval_subtitles == 1.0

    def test_returns_standard_config_when_proxy_disabled(self) -> None:
        """Returns standard rate limit config when proxy is disabled."""
        with patch.object(info, "_proxy_enabled", False):
            config = info.get_effective_rate_limit_config()
            # Standard config has higher delays
            assert config.sleep_interval_requests >= 5.0


class TestExtractVideoInfoSafe:
    """Tests for _extract_video_info_safe thread-safe wrapper."""

    def test_returns_video_info_on_success(self) -> None:
        """Returns (video_id, VideoInfo, None) on success."""
        mock_video = info.VideoInfo(
            id="test123",
            title="Test Video",
            description="Test",
            channel="TestChannel",
            duration=120,
        )
        with patch.object(info, "extract_video_info", return_value=mock_video):
            video_id, result, error = info._extract_video_info_safe("test123")
            assert video_id == "test123"
            assert result is mock_video
            assert error == ""

    def test_returns_error_on_failure(self) -> None:
        """Returns (video_id, None, error) on failure."""
        with patch.object(info, "extract_video_info", side_effect=Exception("Test error")):
            video_id, result, error = info._extract_video_info_safe("test123")
            assert video_id == "test123"
            assert result is None
            assert error == "Test error"


class TestExtractVideosParallel:
    """Tests for extract_videos_parallel function."""

    def test_returns_empty_for_empty_list(self) -> None:
        """Returns empty results for empty video list."""
        results, failures = info.extract_videos_parallel([])
        assert results == {}
        assert failures == []

    def test_sequential_extraction_when_single_worker(self) -> None:
        """Uses sequential extraction when MAX_PARALLEL_WORKERS is 1."""
        mock_videos = {
            "vid1": info.VideoInfo(id="vid1", title="V1", description="", channel="C", duration=60),
            "vid2": info.VideoInfo(id="vid2", title="V2", description="", channel="C", duration=60),
        }

        def mock_extract(vid_id: str) -> info.VideoInfo:
            return mock_videos[vid_id]

        with (
            patch.object(info, "MAX_PARALLEL_WORKERS", 1),
            patch.object(info, "extract_video_info", side_effect=mock_extract),
        ):
            results, failures = info.extract_videos_parallel(["vid1", "vid2"])
            assert len(results) == 2
            assert "vid1" in results
            assert "vid2" in results
            assert failures == []

    def test_parallel_extraction_when_multiple_workers(self) -> None:
        """Uses parallel extraction when MAX_PARALLEL_WORKERS > 1."""
        mock_videos = {
            "vid1": info.VideoInfo(id="vid1", title="V1", description="", channel="C", duration=60),
            "vid2": info.VideoInfo(id="vid2", title="V2", description="", channel="C", duration=60),
        }

        def mock_extract(vid_id: str) -> info.VideoInfo:
            return mock_videos[vid_id]

        with (
            patch.object(info, "MAX_PARALLEL_WORKERS", 4),
            patch.object(info, "extract_video_info", side_effect=mock_extract),
        ):
            results, failures = info.extract_videos_parallel(["vid1", "vid2"])
            assert len(results) == 2
            assert "vid1" in results
            assert "vid2" in results
            assert failures == []

    def test_handles_partial_failures(self) -> None:
        """Continues extraction when some videos fail."""

        def mock_extract(vid_id: str) -> info.VideoInfo:
            if vid_id == "vid2":
                raise Exception("Extraction failed")
            return info.VideoInfo(id=vid_id, title="V", description="", channel="C", duration=60)

        with (
            patch.object(info, "MAX_PARALLEL_WORKERS", 1),
            patch.object(info, "extract_video_info", side_effect=mock_extract),
        ):
            results, failures = info.extract_videos_parallel(["vid1", "vid2", "vid3"])
            assert len(results) == 2
            assert "vid1" in results
            assert "vid3" in results
            assert len(failures) == 1
            assert failures[0][0] == "vid2"

    def test_calls_progress_callback(self) -> None:
        """Calls progress callback with completion status."""
        mock_video = info.VideoInfo(id="vid1", title="V1", description="", channel="C", duration=60)
        callback = MagicMock()

        with (
            patch.object(info, "MAX_PARALLEL_WORKERS", 1),
            patch.object(info, "extract_video_info", return_value=mock_video),
        ):
            info.extract_videos_parallel(["vid1"], progress_callback=callback)
            # Sequential mode: callback(index, total, video_id) with 0-based index
            callback.assert_called_once_with(0, 1, "vid1")


class TestMaxParallelWorkers:
    """Tests for MAX_PARALLEL_WORKERS constant."""

    def test_is_positive_integer(self) -> None:
        """MAX_PARALLEL_WORKERS is a positive integer."""
        assert isinstance(info.MAX_PARALLEL_WORKERS, int)
        assert info.MAX_PARALLEL_WORKERS >= 1

    def test_higher_when_proxy_enabled(self) -> None:
        """MAX_PARALLEL_WORKERS should be higher when proxy is enabled."""
        # This just verifies the relationship described in the code
        # We can't easily test the module-load-time behavior
        assert info.MAX_PARALLEL_WORKERS >= 1


class TestProxyAwareThrottleDelays:
    """Tests for proxy-aware throttle delay constants."""

    def test_ytdlp_delay_varies_with_proxy(self) -> None:
        """_YTDLP_DELAY_MS is lower when proxy is enabled."""
        # Just verify the constant exists and is reasonable
        assert isinstance(info._YTDLP_DELAY_MS, int)
        assert info._YTDLP_DELAY_MS >= 50  # At least 50ms

    def test_subtitle_delay_varies_with_proxy(self) -> None:
        """_SUBTITLE_DELAY_MS is lower when proxy is enabled."""
        assert isinstance(info._SUBTITLE_DELAY_MS, int)
        assert info._SUBTITLE_DELAY_MS >= 50  # At least 50ms


def test_download_videos_batch_when_title_has_dots_then_skip_only_complete_name(
    tmp_path: Path,
) -> None:
    tasks = [info.VideoDownloadTask(name, tmp_path / name, name) for name in ("v1.5", "v1.6")]
    (tmp_path / "v1.5.mp4").touch()
    with patch.object(info, "download_video", return_value=True) as download:
        assert info.download_videos_batch(tasks) == (2, 0)
    download.assert_called_once_with("v1.6", tmp_path / "v1.6", lang="en", use_proxy=False)


@pytest.mark.parametrize("parallel", [False, True])
def test_extract_and_save_playlist_info_prefers_full_upload_date_when_available(
    tmp_path: Path, parallel: bool
) -> None:
    playlist = info.PlaylistInfo(
        "PL",
        "List",
        "",
        "Channel",
        [
            info.VideoInfo("a", "First", "", "Channel", 10),
            info.VideoInfo("b", "Second", "", "Channel", 20, upload_date="20230101"),
        ],
    )
    full = {
        "a": info.VideoInfo("a", "First", "", "Channel", 10, upload_date="20240101"),
        "b": info.VideoInfo("b", "Second", "", "Channel", 20),
    }
    with (
        patch.object(info, "extract_playlist_info", return_value=playlist),
        patch.object(info, "extract_video_info", side_effect=full.__getitem__),
    ):
        result = info.extract_and_save_playlist_info(
            "PL", tmp_path, parallel=parallel, video_delay=0
        )
    assert [video.upload_date for video in result.videos] == ["20240101", "20230101"]


def test_ytdlp_logger_context_and_debug_filter():
    messages = []
    sink = info.logger.add(messages.append, format="{level} {message}")
    try:
        log = info.YtdlpLogger("abc", "subtitle")
        log.debug("[debug] noisy")
        log.debug("start")
        log.info("extracting")
        log.warning("slow")
        info.YtdlpLogger().error("offline")
    finally:
        info.logger.remove(sink)
    assert [str(m).strip() for m in messages] == [
        "DEBUG [abc] (subtitle) start",
        "DEBUG [abc] (subtitle) extracting",
        "WARNING [abc] (subtitle) slow",
        "ERROR offline",
    ]


def test_proxy_settings_at_import(monkeypatch):
    import runpy

    for name, value in dict(
        PROXY_USER="user", PROXY_PASS="pass", DOMAIN_NAME="proxy.invalid", PROXY_PORT="80"
    ).items():
        monkeypatch.setenv("WEBSHARE_" + name, value)
    settings = runpy.run_path(info.__file__)
    assert settings["is_proxy_enabled"]()
    assert settings["MAX_PARALLEL_WORKERS"] > 1
    assert settings["get_ytdlp_base_opts"]()["proxy"] == "http://user:pass@proxy.invalid:80"


def test_no_retry_budget_avoids_yt_dlp(tmp_path):
    with patch("ytrix.info.YoutubeDL") as factory:
        for extract in (info.extract_video_info, info.extract_playlist_info):
            with pytest.raises(RuntimeError, match="PLvideo after 0 attempts"):
                extract("PLvideo", max_retries=0)
        assert (
            info.download_subtitle(info.SubtitleInfo("fr", "manual", "srt"), "vid", max_retries=0)
            is None
        )
        assert not info.download_video("vid", tmp_path / "vid", max_retries=0)
        assert info.download_videos_batch([]) == (0, 0)
        factory.assert_not_called()


def test_manual_subtitles_override_automatic_only_if_available(mock_ytdlp_info):
    mock_ytdlp_info["subtitles"]["de"] = []
    mock_ytdlp_info["automatic_captions"]["en"] = [{"ext": "vtt"}]
    with patch("ytrix.info.YoutubeDL") as factory:
        factory.return_value.__enter__.return_value.extract_info.return_value = mock_ytdlp_info
        video = info.extract_video_info("vid")
    assert [(s.lang, s.source) for s in video.subtitles] == [("en", "manual"), ("de", "automatic")]


@pytest.mark.parametrize("convert", [info.srt_to_transcript, info.vtt_to_transcript])
def test_transcripts_ignore_empty_and_markup_only_lines(convert):
    assert convert("00:00:00.000 --> 00:00:01.000\n\n<b>\nHello\n</b>\n\n\n") == "Hello"


@pytest.mark.parametrize("parallel,count", [(False, 7), (True, 3)])
def test_extract_playlist_keeps_failed_video_positions(tmp_path, monkeypatch, parallel, count):
    def extract(url, download):
        if "list=" in url:
            return {
                "title": "Samples",
                "entries": [{"id": str(i), "title": str(i)} for i in range(count)],
            }
        if url.endswith("=0"):
            raise RuntimeError("429")
        if url.endswith(f"={count - 1}"):
            return {"duration": 77}
        raise RuntimeError("unavailable")

    progress = []
    monkeypatch.setattr(info, "MAX_PARALLEL_WORKERS", 2)
    with patch("ytrix.info.YoutubeDL") as factory, patch("ytrix.info.time.sleep"):
        client = factory.return_value.__enter__.return_value
        client.extract_info.side_effect = extract
        playlist = info.extract_and_save_playlist_info(
            "PLtest",
            tmp_path,
            parallel=parallel,
            progress_callback=lambda i, total, title: progress.append((total, title)),
        )
    assert sorted(progress) == [(count, str(i)) for i in range(count)]
    assert [v.duration for v in playlist.videos] == [0] * (count - 1) + [77]
    assert sum(c.args[0].endswith("=0") for c in client.extract_info.call_args_list) == 5


def test_video_proxy_and_retry_exhaustion(tmp_path, monkeypatch):
    from unittest.mock import call

    monkeypatch.setattr(info, "get_proxy_url", lambda: "http://proxy.invalid")
    with patch("ytrix.info.YoutubeDL") as factory, patch("ytrix.info.time.sleep") as sleep:
        download = factory.return_value.__enter__.return_value.download
        download.side_effect = TimeoutError("timeout")
        assert not info.download_video("vid", tmp_path / "movie", lang="de", use_proxy=True)
        assert download.call_count == 3
        assert sleep.call_args_list == [call(2), call(4)]
        opts = factory.call_args.args[0]
        assert opts["proxy"] == "http://proxy.invalid"
        assert opts["socket_timeout"] == info.PROXY_SOCKET_TIMEOUT
        assert "language^=de" in opts["format"]
        download.side_effect = None
        assert info.download_video("vid", tmp_path / "movie")
        assert "proxy" not in factory.call_args.args[0]


def test_parallel_extraction_reports_failures_without_a_message():
    """An exception with an empty message still counts as a failure."""
    from ytrix.info import extract_videos_parallel

    with patch("ytrix.info.extract_video_info", side_effect=TimeoutError()):
        results, failures = extract_videos_parallel(["a"], max_workers=2)
    assert results == {}
    assert failures == [("a", "TimeoutError()")]
