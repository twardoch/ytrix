"""Tests for general CLI behaviour."""
# this_file: tests/test_cli_general.py

import json
import subprocess
import sys
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from ytrix import __version__, quota
from ytrix.__main__ import YtrixCLI
from ytrix.config import get_config_dir, load_config
from ytrix.projects import get_project_manager

pytest_plugins = ["tests.cli_fixtures"]


class TestVersion:
    """Tests for version command."""

    def test_version_prints_version(self, cli: YtrixCLI, capsys) -> None:
        """Version command prints version string."""
        cli.version()
        captured = capsys.readouterr()
        assert __version__ in captured.out

    def test_version_json_output(self, cli_json: YtrixCLI, capsys) -> None:
        """Version with JSON output returns dict."""
        import json as json_mod

        cli_json.version()
        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["version"] == __version__


class TestConfig:
    """Tests for config command."""

    def test_config_shows_paths(self, cli: YtrixCLI, capsys, tmp_path: Path) -> None:
        """Config command shows config and token paths."""
        with patch("ytrix.cli.general.get_config_dir", return_value=tmp_path):
            cli.config()
        captured = capsys.readouterr()
        assert "Config path:" in captured.out
        assert "Token path:" in captured.out

    def test_config_shows_not_found_when_missing(
        self, cli: YtrixCLI, capsys, tmp_path: Path
    ) -> None:
        """Config command shows not found when config missing."""
        with patch("ytrix.cli.general.get_config_dir", return_value=tmp_path):
            cli.config()
        captured = capsys.readouterr()
        assert "Config file not found" in captured.out
        assert "Setup guide:" in captured.out

    def test_config_shows_content_when_exists(self, cli: YtrixCLI, capsys, tmp_path: Path) -> None:
        """Config command shows content when config exists."""
        config_file = tmp_path / "config.toml"
        config_file.write_text("channel_id = 'UCtest'\n[oauth]\nclient_id = 'id'\n")
        with patch("ytrix.cli.general.get_config_dir", return_value=tmp_path):
            cli.config()
        captured = capsys.readouterr()
        assert "Config file exists" in captured.out
        assert "channel_id" in captured.out

    def test_config_masks_secrets(self, cli: YtrixCLI, capsys, tmp_path: Path) -> None:
        """Config command masks client_secret."""
        config_file = tmp_path / "config.toml"
        config_file.write_text(
            "channel_id = 'UCtest'\n[oauth]\nclient_id = 'id'\nclient_secret = 'mysecret'\n"
        )
        with patch("ytrix.cli.general.get_config_dir", return_value=tmp_path):
            cli.config()
        captured = capsys.readouterr()
        assert "mysecret" not in captured.out
        assert "<hidden>" in captured.out

    def test_config_json_output(self, cli_json: YtrixCLI, capsys, tmp_path: Path) -> None:
        """Config with JSON output returns dict."""
        import json as json_mod

        with patch("ytrix.cli.general.get_config_dir", return_value=tmp_path):
            cli_json.config()
        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert "config_path" in parsed
        assert "config_exists" in parsed
        assert parsed["config_exists"] is False


class TestCacheCommands:
    """Tests for cache_stats and cache_clear commands."""

    def test_cache_stats_shows_info(self, cli: YtrixCLI, capsys) -> None:
        """cache_stats command shows cache statistics."""
        mock_stats = {
            "path": "/tmp/cache.db",
            "size_mb": 1.5,
            "playlists": {"valid": 5, "total": 10},
            "videos": {"valid": 100, "total": 150},
            "playlist_videos": {"valid": 50, "total": 75},
            "channel_playlists": {"valid": 2, "total": 3},
        }
        with patch("ytrix.cli.general.cache.get_cache_stats", return_value=mock_stats):
            cli.cache_stats()

        captured = capsys.readouterr()
        assert "/tmp/cache.db" in captured.out
        assert "1.5 MB" in captured.out
        assert "playlists: 5 valid / 10 total" in captured.out
        assert "videos: 100 valid / 150 total" in captured.out

    def test_cache_stats_json_output(self, cli_json: YtrixCLI, capsys) -> None:
        """cache_stats with JSON output returns dict."""
        import json as json_mod

        mock_stats = {
            "path": "/tmp/cache.db",
            "size_mb": 1.5,
            "playlists": {"valid": 5, "total": 10},
            "videos": {"valid": 100, "total": 150},
            "playlist_videos": {"valid": 50, "total": 75},
            "channel_playlists": {"valid": 2, "total": 3},
        }
        with patch("ytrix.cli.general.cache.get_cache_stats", return_value=mock_stats):
            cli_json.cache_stats()

        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["path"] == "/tmp/cache.db"
        assert parsed["size_mb"] == 1.5
        assert parsed["playlists"]["valid"] == 5

    def test_cache_stats_no_size(self, cli: YtrixCLI, capsys) -> None:
        """cache_stats handles missing size_mb gracefully."""
        mock_stats = {
            "path": "/tmp/cache.db",
            "playlists": {"valid": 0, "total": 0},
            "videos": {"valid": 0, "total": 0},
            "playlist_videos": {"valid": 0, "total": 0},
            "channel_playlists": {"valid": 0, "total": 0},
        }
        with patch("ytrix.cli.general.cache.get_cache_stats", return_value=mock_stats):
            cli.cache_stats()

        captured = capsys.readouterr()
        assert "/tmp/cache.db" in captured.out
        assert "MB" not in captured.out  # No size_mb field

    def test_cache_clear_all(self, cli: YtrixCLI, capsys) -> None:
        """cache_clear clears all entries."""
        with patch("ytrix.cli.general.cache.clear_cache", return_value=100) as mock_clear:
            cli.cache_clear()

        mock_clear.assert_called_once()
        captured = capsys.readouterr()
        assert "Cleared 100 cache entries" in captured.out

    def test_cache_clear_expired_only(self, cli: YtrixCLI, capsys) -> None:
        """cache_clear --expired-only clears only expired entries."""
        with patch("ytrix.cli.general.cache.clear_expired", return_value=25) as mock_clear:
            cli.cache_clear(expired_only=True)

        mock_clear.assert_called_once()
        captured = capsys.readouterr()
        assert "Cleared 25 expired cache entries" in captured.out

    def test_cache_clear_json_output(self, cli_json: YtrixCLI, capsys) -> None:
        """cache_clear with JSON output returns dict."""
        import json as json_mod

        with patch("ytrix.cli.general.cache.clear_cache", return_value=50):
            cli_json.cache_clear()

        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["deleted"] == 50
        assert parsed["expired_only"] is False

    def test_cache_clear_expired_json_output(self, cli_json: YtrixCLI, capsys) -> None:
        """cache_clear --expired-only with JSON output."""
        import json as json_mod

        with patch("ytrix.cli.general.cache.clear_expired", return_value=10):
            cli_json.cache_clear(expired_only=True)

        captured = capsys.readouterr()
        parsed = json_mod.loads(captured.out)
        assert parsed["deleted"] == 10
        assert parsed["expired_only"] is True


class TestConfigTokenStatus:
    """Tests for config command token status display."""

    def test_config_shows_token_exists(self, cli: YtrixCLI, capsys) -> None:
        """Config shows green when OAuth token exists."""
        config_file = get_config_dir() / "config.toml"
        config_file.write_text("channel_id = 'UCtest'\n[oauth]\nclient_id = 'id'\n")
        token_file = get_config_dir() / "token.json"
        token_file.write_text('{"access_token": "test"}')

        cli.config()

        captured = capsys.readouterr()
        assert "OAuth token cached" in captured.out

    def test_config_shows_no_token(self, cli: YtrixCLI, capsys, tmp_path: Path) -> None:
        """Config shows yellow when OAuth token missing."""
        config_file = tmp_path / "config.toml"
        config_file.write_text("channel_id = 'UCtest'\n[oauth]\nclient_id = 'id'\n")
        # No token.json created

        with patch("ytrix.cli.general.get_config_dir", return_value=tmp_path):
            cli.config()

        captured = capsys.readouterr()
        assert "No OAuth token yet" in captured.out


class TestHelpCommand:
    """Tests for help command."""

    def test_help_command_exists(self) -> None:
        """help command exists."""
        assert hasattr(YtrixCLI, "help")
        assert callable(YtrixCLI.help)

    def test_help_command_runs(self, capsys: Any) -> None:
        """help command prints output."""
        with (
            patch("ytrix.cli.base.configure_logging"),
            patch("ytrix.cli.base.api.set_throttle_delay"),
        ):
            cli = YtrixCLI()
            cli.help()
        captured = capsys.readouterr()
        assert "ytrix" in captured.out
        assert "plist2mlist" in captured.out
        assert "--help" in captured.out


def test_config_subprocess_emits_one_masked_document(tmp_path: Path) -> None:
    import os

    config = tmp_path / ".ytrix" / "config.toml"
    config.parent.mkdir()
    config.write_text('client_id = "visible"\nclient_secret = "private-value"\n')
    result = subprocess.run(
        [sys.executable, "-m", "ytrix", "--json-output", "config"],
        env={**os.environ, "HOME": str(tmp_path)},
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    data = json.loads(result.stdout)
    assert data["config_path"] == str(config)
    assert "private-value" not in result.stdout
    assert "<hidden>" in data["config_content"]
    assert "visible" in data["config_content"]


@pytest.mark.parametrize("as_json", [True, False])
def test_config_redacts_nested_credentials_and_proxy(as_json, capsys) -> None:
    (get_config_dir() / "config.toml").write_text("""
channel_id = "UC123"
proxies = ["https://private-user:private-pass@localhost:80"]
[[projects]]
name = "studio"
client_id = "visible"
client_secret = '''private-first
private-second'''
[projects.extra]
accessTOKEN = "private-token"
api_key = "private-key"
password = ["private-password"]
WEBSHARE_PROXY_PASS = "private-pass"
credentials = { login = "private-login" }
""")
    YtrixCLI(json_output=as_json).config()
    out = capsys.readouterr().out
    assert "private-" not in out
    assert "visible" in out and out.count("<hidden>") == 7


@pytest.mark.parametrize("section", ["[oauth]", "[[projects]]"])
def test_ls_invalid_config_hides_secret(section: str, cli_json: YtrixCLI) -> None:
    (get_config_dir() / "config.toml").write_text(
        f'channel_id = "UC123"\n{section}\nclient_secret = "private-secret"'
    )
    with pytest.raises(ValueError, match="client_id") as error:
        cli_json.ls()
    assert "private-secret" not in str(error.value)


@pytest.mark.parametrize("as_json", [True, False])
def test_config_parse_failure_hides_content(as_json, capsys) -> None:
    (get_config_dir() / "config.toml").write_text("client_secret = '''\nprivate-value")
    YtrixCLI(json_output=as_json).config()
    out = capsys.readouterr().out
    assert "private-value" not in out
    assert "parse" in out
    if as_json:
        assert "config_content" not in json.loads(out)


def test_config_named_token_status(capsys) -> None:
    folder = get_config_dir()
    (folder / "config.toml").write_text("""
channel_id = "UC123"
[[projects]]
name = "studio"
client_id = "a"
client_secret = "a"
""")
    token = folder / "tokens" / "studio.json"
    token.parent.mkdir()
    token.write_text("{}")
    result = YtrixCLI(json_output=True).config()
    assert result["token_path"] == str(token)
    assert result["token_exists"] is True
    assert not (folder / "quota_state.json").exists()
    YtrixCLI().config()
    assert "OAuth token cached" in capsys.readouterr().out


def test_config_active_project_and_overrides(cli_json: YtrixCLI) -> None:
    folder = get_config_dir()
    (folder / "config.toml").write_text("""
channel_id = "UC123"
[[projects]]
name = "studio"
quota_group = "music"
client_id = "a"
client_secret = "a"
[[projects]]
name = "backup"
client_id = "b"
client_secret = "b"
""")
    manager = get_project_manager(load_config())
    manager.select_project("backup")
    for options, name in [
        ({}, "backup"),
        ({"project": "studio", "quota_group": "default"}, "studio"),
        ({"quota_group": "music"}, "studio"),
    ]:
        result = YtrixCLI(json_output=True, **options).config()
        assert result["token_path"] == str(folder / "tokens" / f"{name}.json")
    assert manager.current_project.name == "backup"
    assert YtrixCLI(project="missing", json_output=True).config()["success"] is False


def test_config_legacy_with_named_backup(cli_json: YtrixCLI) -> None:
    folder = get_config_dir()
    (folder / "config.toml").write_text("""
channel_id = "UC123"
[oauth]
client_id = "legacy"
client_secret = "a"
[[projects]]
name = "backup"
client_id = "b"
client_secret = "b"
""")
    assert cli_json.config()["token_path"] == str(folder / "token.json")


def test_config_masks_json_secret(capsys) -> None:
    (get_config_dir() / "config.toml").write_text(
        "channel_id = 'UC123'\n[oauth]\nclient_secret = 'sensitive'"
    )
    result = YtrixCLI(json_output=True).config()
    assert json.loads(capsys.readouterr().out) == result
    assert json.loads(result["config_content"]) == {
        "channel_id": "UC123",
        "oauth": {"client_secret": "<hidden>"},
    }


def test_config_missing_bundled_setup(capsys, tmp_path: Path) -> None:
    with patch("ytrix.cli.general.resources.files", return_value=tmp_path):
        YtrixCLI().config()
    assert "https://github.com/twardoch/ytrix" in capsys.readouterr().out


def test_quota_status_json(capsys) -> None:
    quota.record_quota("playlists.insert")
    result = YtrixCLI(json_output=True).quota_status()
    assert json.loads(capsys.readouterr().out) == result
    assert result["used"] == 50
    assert result["operations"] == {"playlists.insert": 1}
    assert result["reset_in"].endswith("m")


@pytest.mark.parametrize("configured", [True, False])
def test_quota_status_json_no_projects(cli_json: YtrixCLI, configured: bool) -> None:
    if configured:
        (get_config_dir() / "config.toml").write_text("channel_id = 'UC123'")
    assert cli_json.quota_status(all_projects=True)["projects"] == []


def test_quota_status_json_reads_persisted_projects(cli_json: YtrixCLI) -> None:
    (get_config_dir() / "config.toml").write_text("""
channel_id = "UC123"
[[projects]]
name = "studio"
client_id = "a"
client_secret = "a"
""")
    get_project_manager(load_config()).record_quota(51)
    result = subprocess.run(
        [sys.executable, "-m", "ytrix", "--json-output", "quota_status", "--all-projects"],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    projects = json.loads(result.stdout)["projects"]
    assert cli_json.quota_status(all_projects=True)["projects"] == projects
    (project,) = projects
    assert project["name"] == "studio"
    assert project["quota_used"] == 51
    assert project["current"] is True


def test_quota_status_without_projects(capsys) -> None:
    (get_config_dir() / "config.toml").write_text("channel_id = 'UC123'")
    YtrixCLI().quota_status()
    out = capsys.readouterr().out
    assert "Project: default (default)" in out
    assert "Today's Operations" not in out
    assert "All Projects:" not in out


def test_quota_status_reports_exhaustion_and_projects(capsys) -> None:
    (get_config_dir() / "config.toml").write_text("""
channel_id = "UC123"
[[projects]]
name = "studio"
quota_group = "music"
client_id = "a"
client_secret = "a"
[[projects]]
name = "backup"
client_id = "b"
client_secret = "b"
""")
    quota.record_quota("playlists.insert", units=10000)
    YtrixCLI().quota_status(all_projects=True)
    out = capsys.readouterr().out
    assert "Project: studio (music)" in out
    assert "Today's Operations" in out and "playlists.insert" in out
    assert "Daily quota limit reached" in out
    projects = out.split("All Projects:")[1]
    assert "studio (music): 0 / 10,000 ACTIVE" in projects
    assert "backup (default): 0 / 10,000" in projects
    assert projects.count("ACTIVE") == 1
