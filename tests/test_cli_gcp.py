"""Tests for gcp CLI behaviour."""
# this_file: tests/test_cli_gcp.py

import json
import subprocess
from unittest.mock import patch

import pytest

from ytrix import gcptrix
from ytrix.__main__ import YtrixCLI


class TestGcpCommands:
    """Tests for GCP project management commands."""

    def test_gcp_clone_command_exists(self) -> None:
        """gcp_clone command exists."""
        assert hasattr(YtrixCLI, "gcp_clone")
        assert callable(YtrixCLI.gcp_clone)

    def test_gcp_inventory_command_exists(self) -> None:
        """gcp_inventory command exists."""
        assert hasattr(YtrixCLI, "gcp_inventory")
        assert callable(YtrixCLI.gcp_inventory)

    @pytest.mark.parametrize(
        ("command", "args"),
        [
            ("gcp_clone", ("test-project", "2")),
            ("gcp_inventory", ("test-project",)),
            ("gcp_init", ("test-project",)),
        ],
    )
    @pytest.mark.parametrize("as_json", [False, True])
    def test_requires_gcloud(self, command, args, as_json, capsys):
        with patch("ytrix.gcptrix.shutil.which", return_value=None):
            result = getattr(YtrixCLI(json_output=as_json), command)(*args)
        output = capsys.readouterr().out
        if as_json:
            assert result is not None
            assert result["success"] is False
            assert "gcloud" in result["error"].lower()
            assert json.loads(output) == result
        else:
            assert result is None
            assert "gcloud CLI not found" in output


def test_gcp_clone_json_and_help(gcloud, capsys):
    assert "iam policies" not in YtrixCLI.gcp_clone.__doc__.lower()
    gcloud.side_effect = AUTH
    with patch.object(
        gcptrix, "get_custom_service_accounts", wraps=gcptrix.get_custom_service_accounts
    ) as accounts:
        result = YtrixCLI(json_output=True).gcp_clone("source", "copy", dry_run=True)
    accounts.assert_called_once_with("source", True)
    assert result["success"]
    output = capsys.readouterr()
    assert json.loads(output.out) == result
    assert "Would run: gcloud projects create source-copy" in output.err
    assert gcloud.call_count == 2


@pytest.fixture
def gcloud():
    with (
        patch("ytrix.gcptrix.shutil.which", return_value="/bin/gcloud"),
        patch("ytrix.gcptrix.subprocess.run") as run,
    ):
        yield run


def reply(data=""):
    stdout = data if isinstance(data, str) else json.dumps(data)
    return subprocess.CompletedProcess("gcloud", 0, stdout, "")


AUTH = [reply("user@example.org\n"), reply("token")]
DENIED = subprocess.CalledProcessError(1, "gcloud", stderr="permission denied")
INFO = {"name": "My Project", "projectNumber": "123", "parent": {"type": "folder", "id": "456"}}
LABELS = {"labels": {"env": "dev"}}
BILLING = {"billingEnabled": True, "billingAccountName": "billingAccounts/099"}
SERVICES = [
    {"state": "ENABLED", "config": {"name": "youtube.googleapis.com"}},
    {"state": "DISABLED", "config": {"name": "unused"}},
]
ACCOUNTS = [
    {"email": "worker@source.iam.gserviceaccount.com", "displayName": "Worker Bot"},
    {"email": "123-compute@source.iam.gserviceaccount.com"},
    {"email": "other@example.org"},
]


@pytest.mark.parametrize(
    ("responses", "message"),
    [
        ([reply("(unset)")], "No active gcloud account"),
        ([DENIED], "No active gcloud account"),
        ([AUTH[0], DENIED], "Credentials are invalid or expired"),
    ],
)
def test_authentication_stops_before_creation(gcloud, capsys, responses, message):
    gcloud.side_effect = responses
    assert YtrixCLI().gcp_init("target") is None
    output = capsys.readouterr().out
    assert message in output and "gcloud auth login" in output
    assert gcloud.call_count == len(responses)


@pytest.mark.parametrize(
    ("command", "args", "responses", "message"),
    [
        ("gcp_inventory", ("source",), [DENIED], "Cannot access project: source"),
        ("gcp_clone", ("source", "copy"), [DENIED], "Cannot access project: source"),
        (
            "gcp_clone",
            ("source", "copy"),
            [reply(), reply([INFO])],
            "Project already exists: source-copy",
        ),
        (
            "gcp_clone",
            ("source", "copy"),
            [reply(), reply([]), DENIED],
            "Failed to get project info",
        ),
        (
            "gcp_clone",
            ("source", "copy"),
            [reply(), reply([]), reply(INFO), DENIED],
            "Failed to create project",
        ),
        ("gcp_init", ("target",), [reply([INFO])], "Project already exists: target"),
        ("gcp_init", ("target",), [reply([]), DENIED], "Failed to create project"),
    ],
)
def test_failed_project_step_stops_command(gcloud, capsys, command, args, responses, message):
    gcloud.side_effect = [*AUTH, *responses]
    assert getattr(YtrixCLI(), command)(*args) is None
    assert message in capsys.readouterr().out
    assert gcloud.call_count == 2 + len(responses)


@pytest.mark.parametrize("as_json", [False, True])
def test_inventory(gcloud, capsys, as_json):
    gcloud.side_effect = [
        *AUTH,
        reply("source"),
        reply(INFO),
        reply(LABELS),
        reply(BILLING),
        reply(ACCOUNTS),
        reply(SERVICES),
    ]
    result = YtrixCLI(json_output=as_json).gcp_inventory("source")
    output = capsys.readouterr().out
    if as_json:
        assert (
            json.loads(output)
            == result
            == {
                "success": True,
                "project_id": "source",
                "project_number": "123",
                "name": "My Project",
                "parent": INFO["parent"],
                "labels": {"env": "dev"},
                "billing_enabled": True,
                "billing_account": "099",
                "service_accounts": [a["email"] for a in ACCOUNTS],
                "enabled_services": ["youtube.googleapis.com"],
            }
        )
    else:
        assert result is None
        for line in (
            "folder (456)",
            "env: dev",
            "Account: 099",
            ACCOUNTS[0]["email"],
            "youtube.googleapis.com",
            "Total: 1",
        ):
            assert line in output


def test_restricted_inventory(gcloud, capsys):
    gcloud.side_effect = [
        *AUTH,
        reply("source"),
        DENIED,
        FileNotFoundError(),
        DENIED,
        DENIED,
        DENIED,
    ]
    YtrixCLI().gcp_inventory("source")
    output = capsys.readouterr().out
    assert "Number: N/A" in output and "Not enabled" in output
    assert output.count("(none)") == 3


def test_clone_copies_only_enabled_services_and_custom_accounts(gcloud, capsys):
    gcloud.side_effect = [
        *AUTH,
        reply("source"),
        reply([]),
        reply(INFO),
        reply(),
        reply(LABELS),
        reply(),
        reply(BILLING),
        reply(),
        reply(SERVICES),
        reply(),
        reply(ACCOUNTS),
        reply(),
    ]
    YtrixCLI().gcp_clone("source", "copy")
    assert [c.args[0] for c in gcloud.call_args_list[5::2]] == [
        ["gcloud", "projects", "create", "source-copy", "--folder", "456"],
        ["gcloud", "projects", "update", "source-copy", "--update-labels=env=dev"],
        ["gcloud", "billing", "projects", "link", "source-copy", "--billing-account", "099"],
        ["gcloud", "services", "enable", "youtube.googleapis.com", "--project", "source-copy"],
        [
            "gcloud",
            "iam",
            "service-accounts",
            "create",
            "worker",
            "--project",
            "source-copy",
            "--display-name",
            "Worker Bot",
        ],
    ]
    output = capsys.readouterr().out
    assert "Clone complete: source-copy" in output and "Create OAuth credentials" in output


def test_clone_resource_failures_are_independent(gcloud, capsys):
    gcloud.side_effect = [
        *AUTH,
        reply("source"),
        reply([]),
        reply({"parent": {"type": "organization", "id": "123"}}),
        reply(),
        reply(LABELS),
        DENIED,
        reply(BILLING),
        DENIED,
        DENIED,
        DENIED,
    ]
    YtrixCLI().gcp_clone("source", "copy")
    assert gcloud.call_args_list[5].args[0][-2:] == ["--organization", "123"]
    output = capsys.readouterr().out
    for action in ("copy labels", "configure billing", "enable services", "clone SAs"):
        assert f"Could not {action}" in output


def test_clone_skips_optional_resources_and_missing_billing_id(gcloud, capsys):
    gcloud.side_effect = [
        *AUTH,
        reply("source"),
        reply([]),
        reply({"parent": {"type": "unknown", "id": "123"}}),
        reply(),
        reply({"billingEnabled": True}),
        reply([]),
    ]
    result = YtrixCLI(json_output=True).gcp_clone(
        "source", "copy", skip_labels=True, skip_service_accounts=True
    )
    assert [c.args[0] for c in gcloud.call_args_list[5:]] == [
        ["gcloud", "projects", "create", "source-copy"],
        ["gcloud", "billing", "projects", "describe", "source", "--format=json"],
        ["gcloud", "services", "list", "--project", "source", "--format=json"],
    ]
    assert json.loads(capsys.readouterr().out) == result
    assert result["new_project"] == "source-copy"


def test_empty_labels_do_not_update_project(gcloud):
    gcptrix.set_project_labels("source", {})
    gcloud.assert_not_called()


def test_clone_unavailable_labels(gcloud, capsys):
    gcloud.side_effect = [
        *AUTH,
        reply("source"),
        reply([]),
        reply(INFO),
        reply(),
        DENIED,
        reply({}),
        reply([]),
        reply([]),
    ]
    YtrixCLI().gcp_clone("source", "copy")
    assert not any("update" in c.args[0] for c in gcloud.call_args_list)
    assert "Clone complete: source-copy" in capsys.readouterr().out


@pytest.mark.parametrize("as_json", [False, True])
def test_init(gcloud, capsys, as_json):
    gcloud.side_effect = [
        *AUTH,
        reply([]),
        subprocess.CompletedProcess("gcloud", 0, "", "created"),
        reply(),
        reply(),
    ]
    result = YtrixCLI(json_output=as_json).gcp_init("target", billing_account="099")
    assert [c.args[0] for c in gcloud.call_args_list[3:]] == [
        ["gcloud", "projects", "create", "target"],
        ["gcloud", "billing", "projects", "link", "target", "--billing-account", "099"],
        ["gcloud", "services", "enable", "youtube.googleapis.com", "--project", "target"],
    ]
    output = capsys.readouterr().out
    if as_json:
        assert (
            json.loads(output)
            == result
            == {"success": True, "project_id": "target", "billing_linked": True, "dry_run": False}
        )
    else:
        assert "Project created: target" in output and "ytrix gcp_guide target" in output


@pytest.mark.parametrize("billing", [None, "099"])
def test_init_preview(gcloud, capsys, billing):
    gcloud.side_effect = AUTH
    YtrixCLI().gcp_init("target", billing_account=billing, dry_run=True)
    output = capsys.readouterr()
    assert "DRY RUN" in output.out and "Project created" not in output.out
    assert "Would run: gcloud projects create target" in output.err
    assert ("--billing-account 099" in output.err) == bool(billing)
    assert "services enable youtube.googleapis.com --project target" in output.err
    assert gcloud.call_count == 2


def test_init_warns_on_failed_setup(gcloud, capsys):
    gcloud.side_effect = [*AUTH, reply([]), reply(), DENIED, DENIED]
    YtrixCLI().gcp_init("target", billing_account="099")
    output = capsys.readouterr().out
    assert "Could not link billing" in output and "Could not enable YouTube API" in output


def test_guide_matches_json(capsys):
    cli = YtrixCLI()
    capsys.readouterr()
    cli.gcp_guide("target")
    guide = capsys.readouterr().out
    result = YtrixCLI(json_output=True).gcp_guide("target")
    assert result == json.loads(capsys.readouterr().out)
    assert guide.strip() == result["guide"].strip()
    assert "ytrix projects_auth target" in guide
    for key in ("credentials_url", "consent_url"):
        assert result[key] in guide and result[key].endswith("project=target")


def test_clone_continues_after_individual_resource_failures(gcloud):
    services = [*SERVICES, {"state": "ENABLED", "config": {"name": "storage.googleapis.com"}}]
    accounts = [*ACCOUNTS, {"email": "second@source.iam.gserviceaccount.com"}]
    gcloud.side_effect = [
        *AUTH,
        reply("source"),
        reply([]),
        reply(INFO),
        reply(),
        reply({}),
        reply({}),
        reply(services),
        DENIED,
        reply(),
        reply(accounts),
        DENIED,
        reply(),
    ]
    YtrixCLI().gcp_clone("source", "copy")
    commands = [c.args[0] for c in gcloud.call_args_list]
    assert [cmd[3] for cmd in commands if cmd[1:3] == ["services", "enable"]] == [
        "youtube.googleapis.com",
        "storage.googleapis.com",
    ]
    assert [cmd[4] for cmd in commands if cmd[1:4] == ["iam", "service-accounts", "create"]] == [
        "worker",
        "second",
    ]


def test_clone_reports_what_really_succeeded(gcloud, capsys):
    """Failed services and accounts are named and not counted as done."""

    def run(command, **_kwargs):
        text = " ".join(command)
        if "services enable" in text or "service-accounts create" in text:
            raise DENIED
        for part, answer in {
            "get-value account": "user@example.org",
            "projects list": [],
            "json(labels)": {},
            "billing projects describe": {},
            "services list": SERVICES,
            "service-accounts list": ACCOUNTS,
            "projects describe": INFO,
        }.items():
            if part in text:
                return reply(answer)
        return reply()

    gcloud.side_effect = run
    YtrixCLI().gcp_clone("source", "copy")
    output = capsys.readouterr().out
    assert "Enabled 0 of 1 services" in output
    assert "Created 0 of 1 service accounts" in output
    assert "Could not enable youtube.googleapis.com" in output
    assert "[[projects]]" in output


def test_init_json_reports_failed_billing_link(gcloud, capsys):
    gcloud.side_effect = [*AUTH, reply([]), reply(), DENIED, reply()]
    YtrixCLI(json_output=True).gcp_init("target", billing_account="099")
    assert json.loads(capsys.readouterr().out)["billing_linked"] is False
