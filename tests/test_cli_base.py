"""Tests for base CLI behaviour."""
# this_file: tests/test_cli_base.py

import sys
from unittest.mock import patch

import pytest

from ytrix import quota
from ytrix.__main__ import YtrixCLI, _bind_boolean_flags, main
from ytrix.cli.base import read_playlist_lines
from ytrix.config import Config, OAuthConfig, ProjectConfig
from ytrix.projects import get_project_manager


class TestCLIEntryPoint:
    """Smoke tests for CLI entry point."""

    def test_cli_runs_without_args(self) -> None:
        """CLI shows help when run without arguments."""
        import subprocess

        result = subprocess.run(
            [sys.executable, "-m", "ytrix"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        # Fire shows usage info (exit 0) when no command given
        assert "ytrix" in result.stdout.lower() or "synopsis" in result.stdout.lower()

    def test_cli_version_command(self) -> None:
        """version command shows version."""
        import subprocess

        result = subprocess.run(
            [sys.executable, "-m", "ytrix", "version"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        # Should contain version number
        assert "ytrix" in result.stdout.lower() or "0." in result.stdout

    def test_cli_help_command(self) -> None:
        """help command shows command list."""
        import subprocess

        result = subprocess.run(
            [sys.executable, "-m", "ytrix", "help"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        # Should list commands
        assert "plist2mlist" in result.stdout


class TestCLICommands:
    """Smoke tests for CLI command existence."""

    def test_all_commands_exist(self) -> None:
        """All expected commands exist on CLI class."""
        expected = [
            "version",
            "help",
            "config",
            "ls",
            "plist2mlist",
            "plists2mlist",
            "plists2mlists",
            "plist2mlists",
            "mlists2yaml",
            "yaml2mlists",
            "mlist2yaml",
            "yaml2mlist",
            "cache_stats",
            "cache_clear",
            "journal_status",
        ]
        for cmd in expected:
            assert hasattr(YtrixCLI, cmd), f"Missing command: {cmd}"
            assert callable(getattr(YtrixCLI, cmd)), f"Not callable: {cmd}"

    def test_all_commands_have_docstrings(self) -> None:
        """All commands have docstrings for help text."""
        commands = [
            "version",
            "config",
            "ls",
            "plist2mlist",
            "plists2mlist",
            "plists2mlists",
            "plist2mlists",
            "mlists2yaml",
            "yaml2mlists",
            "mlist2yaml",
            "yaml2mlist",
            "cache_stats",
            "cache_clear",
            "journal_status",
        ]
        for cmd in commands:
            method = getattr(YtrixCLI, cmd)
            assert method.__doc__, f"Missing docstring: {cmd}"
            assert len(method.__doc__) > 10, f"Docstring too short: {cmd}"

    def test_cli_class_has_docstring(self) -> None:
        """CLI class has docstring for Fire main help."""
        assert YtrixCLI.__doc__, "CLI class missing docstring"
        assert "YouTube" in YtrixCLI.__doc__, "Docstring should mention YouTube"
        assert "playlist" in YtrixCLI.__doc__.lower(), "Docstring should mention playlist"

    def test_main_function_exists(self) -> None:
        """Entry point main function exists and is callable."""
        from ytrix.__main__ import main

        assert callable(main), "main() should be callable"


class TestThrottleFlag:
    """Tests for --throttle CLI flag."""

    def test_throttle_default_value(self) -> None:
        """Default throttle is 200ms."""
        from ytrix import api

        original = api.get_throttle_delay()
        try:
            with patch("ytrix.cli.base.configure_logging"):
                YtrixCLI(verbose=False)
            # Should have set to default 200
            assert api.get_throttle_delay() == 200
        finally:
            api.set_throttle_delay(original)

    def test_throttle_custom_value(self) -> None:
        """Custom throttle value is applied."""
        from ytrix import api

        original = api.get_throttle_delay()
        try:
            with patch("ytrix.cli.base.configure_logging"):
                YtrixCLI(verbose=False, throttle=500)
            assert api.get_throttle_delay() == 500
        finally:
            api.set_throttle_delay(original)

    def test_throttle_zero_disables(self) -> None:
        """Throttle of 0 disables throttling."""
        from ytrix import api

        original = api.get_throttle_delay()
        try:
            with patch("ytrix.cli.base.configure_logging"):
                YtrixCLI(verbose=False, throttle=0)
            assert api.get_throttle_delay() == 0
        finally:
            api.set_throttle_delay(original)


class TestProjectFlag:
    """Tests for --project CLI flag."""

    def test_project_flag_stores_value(self) -> None:
        """--project flag stores project name."""
        with (
            patch("ytrix.cli.base.configure_logging"),
            patch("ytrix.cli.base.api.set_throttle_delay"),
        ):
            cli = YtrixCLI(project="backup")
        assert cli._project == "backup"

    def test_project_flag_default_none(self) -> None:
        """--project defaults to None."""
        with (
            patch("ytrix.cli.base.configure_logging"),
            patch("ytrix.cli.base.api.set_throttle_delay"),
        ):
            cli = YtrixCLI()
        assert cli._project is None


@pytest.mark.parametrize("flag", ["--json-output", "--verbose", "--quiet"])
def test_boolean_flag_before_command_does_not_swallow_it(flag, capsys, monkeypatch):
    """`ytrix --flag command` runs the command instead of binding it as the flag's value."""
    monkeypatch.setattr(sys, "argv", ["ytrix", flag, "journal_status"])
    main()
    out = capsys.readouterr().out
    assert '"exists": false' in out if flag == "--json-output" else "No journal found" in out


def test_flag_values_are_left_alone():
    args = ["--project", "ls", "ls", "--count"]
    assert _bind_boolean_flags(args) == args
    assert _bind_boolean_flags(["--json-output"]) == ["--json-output"]
    args = ["--project", "ls", "--json-output", "ls"]
    assert _bind_boolean_flags(args) == ["--project", "ls", "--json-output=True", "ls"]


def test_reminder_once_per_version(isolated_home, capsys):
    from ytrix import __version__

    marker = isolated_home / ".ytrix" / ".last_version"
    YtrixCLI(json_output=True)
    assert not marker.exists()
    YtrixCLI()
    assert "Multi-Project ToS Reminder" in capsys.readouterr().out
    assert marker.read_text() == __version__
    YtrixCLI()
    assert capsys.readouterr().out == ""
    marker.write_text("older")
    YtrixCLI()
    assert "Multi-Project ToS Reminder" in capsys.readouterr().out
    assert marker.read_text() == __version__


def test_single_projects_entry_uses_its_own_credentials(monkeypatch):
    """One [[projects]] entry without [oauth] must not take the legacy path."""
    config = Config(
        channel_id="UC1", projects=[ProjectConfig(name="only", client_id="i", client_secret="s")]
    )
    client = object()
    monkeypatch.setattr("ytrix.projects.ProjectManager.get_client", lambda _self: client)
    assert YtrixCLI()._get_youtube_client(config) is client


def test_mixed_config_prefers_legacy_without_charging_backup() -> None:
    config = Config(
        channel_id="UC1",
        oauth=OAuthConfig(client_id="legacy", client_secret="s"),
        projects=[ProjectConfig(name="backup", client_id="backup", client_secret="s")],
    )
    manager = get_project_manager(config)
    with (
        patch.object(manager, "get_client") as named,
        patch("ytrix.api.get_youtube_client") as legacy,
    ):
        cli = YtrixCLI(project="backup", quota_group="other")
        assert cli._get_youtube_client(config) is named.return_value
        quota.record_quota("playlists.list")
        assert YtrixCLI(quota_group="default")._get_youtube_client(config) is named.return_value
        quota.record_quota("playlists.list")
        assert YtrixCLI()._get_youtube_client(config) is legacy.return_value
        quota.record_quota("playlists.insert")
    assert quota.get_tracker().used == 52
    assert manager.get_state("backup").quota_used == 2


def test_playlist_file_ignores_indented_comments(tmp_path):
    path = tmp_path / "list.txt"
    path.write_text("# note\n    # indented note\n\n  PLa  \nPLb\n")
    assert read_playlist_lines(path) == ["PLa", "PLb"]
