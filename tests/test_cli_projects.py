"""Tests for projects CLI behaviour."""
# this_file: tests/test_cli_projects.py

import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from google.oauth2.credentials import Credentials

from ytrix.__main__ import YtrixCLI
from ytrix.config import get_config_dir, get_token_path, load_config
from ytrix.projects import ProjectManager, get_project_manager

pytest_plugins = ["tests.cli_fixtures"]


class TestProjectCommands:
    """Tests for project management commands."""

    def test_projects_command_exists(self) -> None:
        """projects command exists."""
        assert hasattr(YtrixCLI, "projects")
        assert callable(YtrixCLI.projects)

    def test_projects_auth_command_exists(self) -> None:
        """projects_auth command exists."""
        assert hasattr(YtrixCLI, "projects_auth")
        assert callable(YtrixCLI.projects_auth)

    def test_projects_select_command_exists(self) -> None:
        """projects_select command exists."""
        assert hasattr(YtrixCLI, "projects_select")
        assert callable(YtrixCLI.projects_select)

    def test_projects_add_command_exists(self) -> None:
        """projects_add command exists."""
        assert hasattr(YtrixCLI, "projects_add")
        assert callable(YtrixCLI.projects_add)

    def test_projects_add_when_prompted_then_updates_config(self, tmp_path: Any) -> None:
        """projects_add uses prompts and appends config entry."""
        config_dir = tmp_path / ".ytrix"
        config_dir.mkdir()
        config_file = config_dir / "config.toml"
        config_file.write_text('channel_id = "UC123"\n')
        prompt_values = ["client-id", "client-secret"]

        with (
            patch("ytrix.cli.base.configure_logging"),
            patch("ytrix.cli.base.api.set_throttle_delay"),
            patch("ytrix.cli.projects.get_config_dir", return_value=config_dir),
            patch("ytrix.cli.projects.Prompt.ask", side_effect=prompt_values) as prompt,
            patch("builtins.input", side_effect=["default", "prod", "0"]),
        ):
            cli = YtrixCLI()
            cli.projects_add("newproj")

        updated = config_file.read_text()
        assert 'name = "newproj"' in updated, "Expected new project entry in config"
        assert prompt.call_args_list[0].args[0] == "Client ID", "Expected prompt for client ID"
        assert prompt.call_args_list[1].args[0] == "Client Secret", (
            "Expected prompt for client secret"
        )
        assert prompt.call_args_list[1].kwargs.get("password") is True, (
            "Expected client secret prompt to mask input"
        )


def test_projects_add_json_routes_prompts_to_stderr(cli_json, capsys, isolated_home):

    config = isolated_home / ".ytrix" / "config.toml"
    config.parent.mkdir(exist_ok=True)
    config.write_text('channel_id = "UC123"\n')
    with (
        patch("builtins.input", side_effect=["id", "default", "prod", "0"]),
        patch("getpass.getpass", return_value="secret"),
    ):
        result = cli_json.projects_add("newproj")
    captured = capsys.readouterr()
    assert json.loads(captured.out) == result
    assert result["success"]
    assert "Client ID" in captured.err
    assert "Quota group" in captured.err
    assert "Priority" in captured.err


def test_projects_add_escapes_values_and_rejects_bad_names(cli_json, capsys, isolated_home):
    """User input can never leave config.toml unparseable."""
    config = isolated_home / ".ytrix" / "config.toml"
    config.parent.mkdir(exist_ok=True)
    config.write_text('channel_id = "UC123"\n')
    with (
        patch("builtins.input", side_effect=['a"b', "g", "prod", "0"] * 2),
        patch("getpass.getpass", return_value='s\\"x'),
    ):
        assert cli_json.projects_add("good")["success"]
        assert not cli_json.projects_add("bad name!")["success"]
    project = load_config().get_project("good")
    assert (project.client_id, project.client_secret) == ('a"b', 's\\"x')
    assert load_config().get_project_names() == ["good"]


def test_projects_add_round_trips_unicode_and_controls_privately(
    config_file: Path, cli_json: YtrixCLI
) -> None:
    group = "🍎\x7fteam"
    config_file.chmod(0o644)
    with (
        patch("ytrix.cli.projects.Prompt.ask", side_effect=["id", "secret"]),
        patch("builtins.input", side_effect=[group, "", ""]),
    ):
        assert cli_json.projects_add("new")["success"]
    assert load_config().get_project("new").quota_group == group
    assert config_file.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ('channel_id = "UC"\nprojects = []\n', "inline"),
        ('channel_id = "UC"\nprojects = [42]\n', "Invalid"),
        ('channel_id = "UC', "Invalid"),
    ],
)
def test_projects_add_refuses_incompatible_config(
    config_file: Path, cli_json: YtrixCLI, text: str, reason: str
) -> None:
    config_file.write_text(text)
    with (
        patch("ytrix.cli.projects.Prompt.ask", side_effect=["id", "secret"]),
        patch("builtins.input", side_effect=["", "", ""]),
    ):
        result = cli_json.projects_add("new")
    assert not result["success"] and reason in result["error"]
    assert config_file.read_text() == text


def test_projects_add_failed_replace_preserves_config(
    config_file: Path, cli_json: YtrixCLI
) -> None:
    original = config_file.read_bytes()
    with (
        patch("ytrix.cli.projects.Prompt.ask", side_effect=["id", "secret"]),
        patch("builtins.input", side_effect=["work", "", ""]),
        patch("ytrix.config.os.replace", side_effect=OSError("disk full")),
    ):
        result = cli_json.projects_add("new")
    assert not result["success"] and "disk full" in result["error"]
    assert config_file.read_bytes() == original
    assert list(config_file.parent.iterdir()) == [config_file]


def test_projects_add_preserves_edits_during_prompt(config_file: Path, cli_json: YtrixCLI) -> None:
    edited = 'channel_id = "UC456"\n'

    def edit(*args: Any, **kwargs: Any) -> str:
        config_file.write_text(edited)
        return "value"

    with (
        patch("ytrix.cli.projects.Prompt.ask", side_effect=edit),
        patch("builtins.input", side_effect=["work", "", ""]),
    ):
        result = cli_json.projects_add("new")
    assert not result["success"] and "changed" in result["error"]
    assert config_file.read_text() == edited


@pytest.fixture
def config_file():
    path = get_config_dir() / "config.toml"
    path.write_text(
        'channel_id = "UC123"\n'
        + "".join(
            f'[[projects]]\nname = "p{i}"\nclient_id = "id{i}"\nclient_secret = "secret"\n'
            for i in range(5)
        )
        + 'environment = "dev"\n'
    )
    return path


@pytest.mark.parametrize("as_json", [True, False])
def test_projects_status(config_file, capsys, as_json):
    manager = get_project_manager()
    manager.record_quota(9300)
    manager.mark_exhausted()
    manager.select_project("p1")
    manager.record_quota(7500)
    result = YtrixCLI(json_output=as_json).projects()
    out = capsys.readouterr().out
    if as_json:
        assert json.loads(out) == result
        entries = result["projects"]
        assert [row["name"] for row in entries if row["current"]] == ["p1"]
        assert entries[0]["is_exhausted"]
        assert entries[1]["quota_remaining"] == 2500
        assert entries[-1]["environment"] == "dev"
    else:
        assert result is None
        assert "p0 (exhausted)" in out and "p1 [ACTIVE]" in out
        assert "7,500 / 10,000 (2,500 remaining)" in out
        assert "Quota resets in" in out


@pytest.mark.parametrize("as_json", [True, False])
@pytest.mark.parametrize("name", ["p1", "missing"])
def test_projects_select(config_file, capsys, as_json, name):
    result = YtrixCLI(json_output=as_json).projects_select(name)
    out = capsys.readouterr().out
    success = name == "p1"
    assert ProjectManager(load_config()).current_project.name == ("p1" if success else "p0")
    if as_json:
        assert json.loads(out) == result
        assert result["selected"] == name and result["success"] is success
        if not success:
            assert "not found" in result["error"]
    else:
        assert result is None
        assert ("Selected project 'p1'" if success else "Project 'missing' not found") in out


@pytest.mark.parametrize("as_json", [True, False])
def test_projects_select_warns_when_oauth_remains_default(
    config_file: Path, capsys: pytest.CaptureFixture[str], as_json: bool
) -> None:
    config_file.write_text(
        'channel_id = "UC"\n[oauth]\nclient_id = "legacy"\nclient_secret = "s"\n'
        '[[projects]]\nname = "backup"\nclient_id = "backup"\nclient_secret = "s"\n'
    )
    result = YtrixCLI(json_output=as_json).projects_select("backup")
    output = capsys.readouterr().out
    if as_json:
        assert json.loads(output) == result
        assert result and result["success"]
        output = result["warning"]
    assert "[oauth]" in output and "--project backup" in output
    with patch("ytrix.cli.base.api.get_youtube_client") as legacy:
        YtrixCLI()._get_youtube_client(load_config())
        legacy.assert_called_once()


@pytest.mark.parametrize("as_json", [True, False])
@pytest.mark.parametrize("name", ["p1", None])
def test_projects_auth(config_file, capsys, as_json, name):
    creds = Credentials("access", refresh_token="refresh", client_id="id1", client_secret="secret")

    def authorize(*, port: int, prompt: str | None = None) -> Credentials | None:
        print("Please authorize at the following URL")
        return creds if name else None

    with patch("ytrix.auth.InstalledAppFlow.run_local_server", side_effect=authorize):
        result = YtrixCLI(json_output=as_json).projects_auth(name)
    out, err = capsys.readouterr()
    assert "Please authorize" in err and "Please authorize" not in out
    token = get_token_path(name or "p0")
    if name:
        assert json.loads(token.read_text())["token"] == "access"
        assert token.stat().st_mode & 0o777 == 0o600
    else:
        assert not token.exists()
    error = "Failed to obtain credentials for project 'p0'"
    if as_json:
        expected = {"project": name or "p0", "authenticated": bool(name)}
        if not name:
            expected["error"] = error
        assert json.loads(out) == result == expected
    else:
        assert result is None
        assert ("Project 'p1' authenticated successfully" if name else error) in out


def test_projects_add_missing_config(capsys):
    assert YtrixCLI().projects_add("new") is None
    out = capsys.readouterr().out
    assert "Config file not found" in out and "Run a command first" in out
    assert not (get_config_dir() / "config.toml").exists()


@pytest.mark.parametrize(
    ("name", "credentials", "options", "message"),
    [
        ("p0", [], [], "already exists"),
        ("new", [" "], [], "Client ID is required"),
        ("new", ["id", " "], [], "Client Secret is required"),
        ("new", [KeyboardInterrupt], [], "Cancelled"),
        ("new", ["id", "secret"], [EOFError], "Cancelled"),
        ("new", ["id", "secret"], ["", "", "", "no"], "Cancelled"),
        ("new", ["id", "secret"], ["", "", "", KeyboardInterrupt], "Cancelled"),
    ],
)
def test_projects_add_aborted(config_file, capsys, name, credentials, options, message):
    original = config_file.read_bytes()
    with (
        patch("ytrix.cli.projects.Prompt.ask", side_effect=credentials),
        patch("builtins.input", side_effect=options),
    ):
        assert YtrixCLI().projects_add(name) is None
    assert message in capsys.readouterr().out
    assert config_file.read_bytes() == original


def test_projects_add_confirm_large_group_and_fallbacks(config_file, cli_json, capsys):
    with (
        patch("ytrix.cli.projects.Prompt.ask", side_effect=["id", "secret"]),
        patch("builtins.input", side_effect=["", "qa", "bad", "YES"]),
    ):
        result = cli_json.projects_add("new")
    captured = capsys.readouterr()
    assert json.loads(captured.out) == result
    assert "already have 5 projects" in captured.err
    assert "Invalid environment 'qa'" in captured.err
    project = load_config().get_project("new")
    assert (project.quota_group, project.environment, project.priority) == ("default", "prod", 0)


def test_quota_group_selects_credentials(config_file, mock_youtube_client):
    config_file.write_text(config_file.read_text() + 'quota_group = "work"\n')
    with (
        patch(
            "ytrix.auth.InstalledAppFlow.run_local_server", return_value=Credentials("work-token")
        ),
        patch("googleapiclient.discovery.build", return_value=mock_youtube_client) as build,
    ):
        assert YtrixCLI(quota_group="work", json_output=True).ls() == {"playlists": [], "count": 0}
    assert build.call_args.kwargs["http"].credentials.token == "work-token"
    assert get_token_path("p4").exists()
    assert not get_token_path("p0").exists()


@pytest.mark.parametrize(
    ("name", "scopes", "prompt"),
    [
        (None, ["https://www.googleapis.com/auth/youtube.readonly"], True),
        (None, "https://www.googleapis.com/auth/youtube.readonly", True),
        (None, ["https://www.googleapis.com/auth/youtube"], False),
        (None, [], True),
        ("p0", ["https://www.googleapis.com/auth/youtube.readonly"], True),
        ("p0", ["https://www.googleapis.com/auth/youtube"], True),
    ],
)
def test_projects_auth_checks_saved_scopes(
    config_file: Path, cli_json: YtrixCLI, name: str | None, scopes: str | list[str], prompt: bool
) -> None:
    token = get_token_path("p0")
    token.write_text(
        json.dumps(
            {
                "client_id": "id0",
                "client_secret": "secret",
                "token": "old",
                "refresh_token": "refresh",
                "expiry": "2099-01-01T00:00:00Z",
                "scopes": scopes,
            }
        )
    )
    with patch(
        "ytrix.auth.InstalledAppFlow.run_local_server", return_value=Credentials("new")
    ) as flow:
        assert cli_json.projects_auth(name)["authenticated"]
    assert flow.call_count == int(prompt)
    if name:
        flow.assert_called_once_with(port=0, prompt="consent")
    assert json.loads(token.read_text())["token"] == ("new" if prompt else "old")


@pytest.mark.parametrize(
    ("options", "project"),
    [({}, None), ({"project": "backup"}, "backup"), ({"quota_group": "work"}, "backup")],
)
def test_projects_auth_uses_api_account(
    config_file: Path, options: dict[str, str], project: str | None
) -> None:
    config_file.write_text(
        'channel_id = "UC"\n[oauth]\nclient_id = "legacy"\nclient_secret = "s"\n'
        '[[projects]]\nname = "backup"\nclient_id = "backup"\nclient_secret = "s"\n'
        'quota_group = "work"\n'
    )
    with patch("ytrix.auth.InstalledAppFlow.run_local_server", return_value=Credentials("new")):
        result = YtrixCLI(json_output=True, **options).projects_auth()
    assert result == {"project": project or "default", "authenticated": True}
    assert get_token_path(project).exists()
    assert not get_token_path(None if project else "backup").exists()


@pytest.mark.parametrize("option", ["project", "quota_group"])
def test_empty_selector_cannot_fall_back_to_first_project(config_file: Path, option: str) -> None:
    cli = YtrixCLI(json_output=True, **{option: ""})
    with patch.object(ProjectManager, "get_client"), pytest.raises(ValueError):
        cli._get_youtube_client(load_config())
    assert not cli.config()["success"]
