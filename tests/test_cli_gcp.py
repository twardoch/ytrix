"""Tests for gcp CLI behaviour."""
# this_file: tests/test_cli_gcp.py

import json
import subprocess
from unittest.mock import MagicMock, patch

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
            assert result["failed"] == ["gcloud"]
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
    assert not result["project_created"]
    assert result["failed"] == []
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


@pytest.mark.parametrize(
    ("command", "args", "responses", "step"),
    [
        ("gcp_init", ("target",), [DENIED], "authentication"),
        ("gcp_init", ("target",), [*AUTH, DENIED], "check_target"),
        ("gcp_init", ("target",), [*AUTH, reply([]), DENIED], "create_project"),
        ("gcp_clone", ("source", "copy"), [*AUTH, reply(), DENIED], "check_target"),
        ("gcp_clone", ("source", "copy"), [*AUTH, DENIED], "source_access"),
    ],
)
def test_setup_stops_with_failed_step(gcloud, capsys, command, args, responses, step):
    gcloud.side_effect = responses
    result = getattr(YtrixCLI(json_output=True), command)(*args)
    assert json.loads(capsys.readouterr().out) == result
    assert not result["success"] and result["failed"] == [step]
    assert result["error"] and gcloud.call_count == len(responses)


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


@pytest.mark.parametrize("as_json", [False, True])
def test_clone_copies_only_enabled_services_and_custom_accounts(gcloud, capsys, as_json):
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
    result = YtrixCLI(json_output=as_json).gcp_clone("source", "copy")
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
    if as_json:
        assert json.loads(output) == result
        assert result["success"] and result["project_created"]
        assert result["billing_linked"] and result["labels_copied"] == 1
        assert result["enabled_services"] == ["youtube.googleapis.com"]
        assert result["created_service_accounts"] == ["worker"]
        assert result["failed"] == []
    else:
        assert "Clone complete: source-copy" in output and "Create OAuth credentials" in output


@pytest.mark.parametrize("as_json", [False, True])
def test_clone_resource_failures_are_independent(gcloud, capsys, as_json):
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
    result = YtrixCLI(json_output=as_json).gcp_clone("source", "copy")
    assert gcloud.call_args_list[5].args[0][-2:] == ["--organization", "123"]
    output = capsys.readouterr().out
    if as_json:
        assert json.loads(output) == result
        assert not result["success"] and result["project_created"]
        assert not result["billing_linked"] and result["labels_copied"] == 0
        assert result["failed"] == ["labels", "billing", "services", "service_accounts"]
    else:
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
    assert not result["success"] and result["failed"] == ["billing"]


def test_empty_labels_do_not_update_project(gcloud):
    gcloud.return_value = reply()
    labels = gcptrix.get_project_labels("source")
    assert labels == {}
    gcptrix.set_project_labels("source", labels)
    gcloud.assert_called_once()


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
    assert "Could not copy labels" in capsys.readouterr().out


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
            == {
                "success": True,
                "project_id": "target",
                "project_created": True,
                "billing_linked": True,
                "youtube_enabled": True,
                "failed": [],
                "dry_run": False,
            }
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


def test_init_json_reports_failed_youtube_api(gcloud, capsys):
    gcloud.side_effect = [*AUTH, reply([]), reply(), DENIED]
    result = YtrixCLI(json_output=True).gcp_init("target")
    assert json.loads(capsys.readouterr().out) == result
    assert not result["success"] and result["project_created"]
    assert not result["youtube_enabled"] and result["failed"] == ["service:youtube.googleapis.com"]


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


def test_clone_continues_after_individual_resource_failures(gcloud, capsys):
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
    result = YtrixCLI(json_output=True).gcp_clone("source", "copy")
    assert json.loads(capsys.readouterr().out) == result
    assert not result["success"] and result["project_created"]
    assert result["enabled_services"] == ["storage.googleapis.com"]
    assert result["created_service_accounts"] == ["second"]
    assert result["failed"] == ["service:youtube.googleapis.com", "service_account:worker"]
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
    result = json.loads(capsys.readouterr().out)
    assert not result["billing_linked"] and result["youtube_enabled"]
    assert not result["success"] and result["failed"] == ["billing"]


CLONE_CREATED = [*AUTH, reply("source"), reply([]), reply(INFO), reply()]


def test_clone_filters_firebase_prefix_only_on_account_id(
    gcloud: MagicMock, capsys: pytest.CaptureFixture[str]
) -> None:
    source = "my-firebase-adminsdk"
    custom = ["worker", "my-firebase-adminsdk", "firebase-adminsdkbackup", "firebase-adminsdk"]
    accounts = [
        {"email": f"{name}@{source}.iam.gserviceaccount.com"}
        for name in [*custom, "firebase-adminsdk-abcd"]
    ]
    gcloud.side_effect = [
        *CLONE_CREATED,
        reply({}),
        reply({}),
        reply([]),
        reply(accounts),
        *(reply() for _ in custom),
    ]
    result = YtrixCLI(json_output=True).gcp_clone(source, "copy")
    assert json.loads(capsys.readouterr().out) == result
    assert result["success"]
    assert result["created_service_accounts"] == custom


@pytest.mark.parametrize(
    ("labels", "billing", "services", "accounts"),
    [
        ('{"labels":', '{"billingEnabled":', [{"config": {"name": "youtube"}}], "["),
        ({"labels": ["bad"]}, {"billingAccountName": 42}, [{"state": "ENABLED"}], [{}]),
        ([], [], {}, [None]),
        ({"labels": {"name": 1}}, {"billingEnabled": "no"}, [None], [{"email": 1}]),
    ],
)
def test_clone_malformed_responses_preserve_partial_json(
    gcloud: MagicMock,
    capsys: pytest.CaptureFixture[str],
    labels: object,
    billing: object,
    services: object,
    accounts: object,
) -> None:
    gcloud.side_effect = [
        *CLONE_CREATED,
        reply(labels),
        reply(billing),
        reply(services),
        reply(accounts),
    ]
    result = YtrixCLI(json_output=True).gcp_clone("source", "copy")
    assert json.loads(capsys.readouterr().out) == result
    assert not result["success"] and result["project_created"]
    assert result["failed"] == ["labels", "billing", "services", "service_accounts"]


def test_clone_missing_service_state_keeps_successful_accounts(
    gcloud: MagicMock, capsys: pytest.CaptureFixture[str]
) -> None:
    missing_state = [{"config": {"name": "youtube.googleapis.com"}}]
    gcloud.side_effect = [
        *CLONE_CREATED,
        reply({}),
        reply({}),
        reply(missing_state),
        reply(ACCOUNTS),
        reply(),
    ]
    result = YtrixCLI(json_output=True).gcp_clone("source", "copy")
    assert json.loads(capsys.readouterr().out) == result
    assert not result["success"] and result["project_created"]
    assert result["failed"] == ["services"]
    assert result["created_service_accounts"] == ["worker"]


@pytest.mark.parametrize(
    ("responses", "step"),
    [
        ([reply({})], "check_target"),
        ([reply([]), reply({"parent": {"type": "folder"}})], "source_info"),
    ],
)
def test_clone_malformed_project_response_stops_before_creation(
    gcloud: MagicMock,
    capsys: pytest.CaptureFixture[str],
    responses: list[subprocess.CompletedProcess[str]],
    step: str,
) -> None:
    gcloud.side_effect = [*AUTH, reply("source"), *responses]
    result = YtrixCLI(json_output=True).gcp_clone("source", "copy")
    assert json.loads(capsys.readouterr().out) == result
    assert not result["success"] and result["failed"] == [step]
