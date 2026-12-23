"""Thin typed wrappers around the ``gcloud`` CLI.

Used by the ``gcp_init``, ``gcp_clone``, ``gcp_inventory`` and ``gcp_guide`` commands.
Every function shells out to ``gcloud``; mutating ones accept ``dry_run``, which
prints the command to stderr (so JSON on stdout stays parseable) instead of running it.
"""
# this_file: ytrix/gcptrix.py

import json
import re
import shlex
import shutil
import subprocess
import sys
from typing import Any

from ytrix.logging import logger

MANAGED_SERVICE_ACCOUNT_PATTERNS = ("-compute@", "@cloudservices", "@cloudbuild", "@appspot")


class GcloudError(Exception):
    """Raised when a gcloud command fails."""


class AuthenticationError(Exception):
    """Raised when gcloud authentication is missing or invalid."""


def _parse_json[T](output: str, expected: type[T]) -> T:
    """Keep malformed gcloud output inside the failed step."""
    try:
        data = json.loads(output)
    except json.JSONDecodeError as exc:
        raise GcloudError("Invalid JSON from gcloud") from exc
    if not isinstance(data, expected):
        raise GcloudError(f"Expected a JSON {expected.__name__} from gcloud")
    return data


def check_gcloud_installed() -> bool:
    """Check if gcloud CLI is installed and accessible."""
    return shutil.which("gcloud") is not None


def run_gcloud_command(
    command: list[str], dry_run: bool = False, allow_failure: bool = False
) -> str:
    """Run a gcloud command and return the output.

    Args:
        command: The gcloud command as a list of strings.
        dry_run: If True, only print what would be run.
        allow_failure: If True, return empty string on failure instead of raising.

    Returns:
        The stdout from the command.

    Raises:
        GcloudError: If the command fails and allow_failure is False.
    """
    if dry_run:
        print(f"Would run: {shlex.join(command)}", file=sys.stderr)
        return ""

    logger.debug("Running: {}", shlex.join(command))

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=True,
        )
        if result.stderr:
            logger.debug("gcloud: {}", result.stderr.strip())
        return result.stdout.strip()
    except subprocess.CalledProcessError as e:
        if allow_failure:
            return ""
        error_msg = e.stderr.strip() if e.stderr else "Unknown error"
        raise GcloudError(f"Command failed: {' '.join(command)}\n{error_msg}") from e
    except FileNotFoundError as e:
        raise GcloudError("gcloud CLI not found. Please install the Google Cloud SDK.") from e


def check_authentication() -> dict[str, Any]:
    """Check if the user is authenticated with gcloud.

    Returns:
        A dict with authentication status and account info.

    Raises:
        AuthenticationError: If not authenticated.
    """
    account = run_gcloud_command(["gcloud", "config", "get-value", "account"], allow_failure=True)

    if not account or account == "(unset)":
        raise AuthenticationError("No active gcloud account found.")

    # Check if credentials are valid by making a simple API call
    try:
        run_gcloud_command(
            ["gcloud", "auth", "print-access-token"],
            allow_failure=False,
        )
    except GcloudError as e:
        raise AuthenticationError(
            f"Credentials are invalid or expired for account: {account}"
        ) from e

    return {"account": account, "authenticated": True}


def check_project_permissions(project_id: str, dry_run: bool = False) -> bool:
    """Check if the user has sufficient permissions on the project.

    Returns:
        True if permissions are sufficient.
    """
    if dry_run:
        return True

    try:
        run_gcloud_command(
            ["gcloud", "projects", "describe", project_id, "--format=value(projectId)"]
        )
        return True
    except GcloudError:
        return False


def get_project_info(project_id: str, dry_run: bool = False) -> dict[str, Any]:
    """Get project information including parent."""
    if dry_run:
        return {"projectId": project_id, "parent": None}

    output = run_gcloud_command(["gcloud", "projects", "describe", project_id, "--format=json"])
    info = _parse_json(output, dict)
    parent = info.get("parent")
    if parent is not None and not (
        isinstance(parent, dict)
        and isinstance(parent.get("type"), str)
        and isinstance(parent.get("id"), str)
    ):
        raise GcloudError("Invalid project parent from gcloud")
    return info


def project_exists(project_id: str, dry_run: bool = False) -> bool:
    """Check if a project with the given ID already exists."""
    if dry_run:
        return False

    output = run_gcloud_command(
        [
            "gcloud",
            "projects",
            "list",
            "--filter",
            f"project_id={project_id}",
            "--format=json",
        ]
    )
    projects = _parse_json(output, list)
    return len(projects) > 0


def get_project_labels(project_id: str, dry_run: bool = False) -> dict[str, str]:
    """Get labels from a project."""
    if dry_run:
        return {}

    output = run_gcloud_command(
        ["gcloud", "projects", "describe", project_id, "--format=json(labels)"]
    )
    if not output:
        return {}
    labels = _parse_json(output, dict).get("labels", {})
    if not isinstance(labels, dict) or not all(isinstance(v, str) for v in labels.values()):
        raise GcloudError("Invalid project labels from gcloud")
    return labels


def set_project_labels(project_id: str, labels: dict[str, str], dry_run: bool = False) -> None:
    """Set labels on a project."""
    if not labels:
        return

    # Format: key1=value1,key2=value2
    label_str = ",".join(f"{k}={v}" for k, v in labels.items())
    run_gcloud_command(
        ["gcloud", "projects", "update", project_id, f"--update-labels={label_str}"],
        dry_run=dry_run,
    )


def create_project(project_id: str, parent: dict[str, str] | None, dry_run: bool = False) -> None:
    """Create a new project with optional parent."""
    command = ["gcloud", "projects", "create", project_id]

    if parent:
        if parent["type"] == "folder":
            command.extend(["--folder", parent["id"]])
        elif parent["type"] == "organization":
            command.extend(["--organization", parent["id"]])

    run_gcloud_command(command, dry_run=dry_run)


def get_billing_info(project_id: str, dry_run: bool = False) -> dict[str, Any]:
    """Get billing information for a project."""
    if dry_run:
        return {}

    output = run_gcloud_command(
        ["gcloud", "billing", "projects", "describe", project_id, "--format=json"]
    )
    info = _parse_json(output, dict)
    if not isinstance(info.get("billingEnabled", False), bool) or not isinstance(
        info.get("billingAccountName", ""), str
    ):
        raise GcloudError("Invalid billing information from gcloud")
    return info


def link_billing(project_id: str, billing_account_id: str, dry_run: bool = False) -> None:
    """Link a project to a billing account."""
    run_gcloud_command(
        [
            "gcloud",
            "billing",
            "projects",
            "link",
            project_id,
            "--billing-account",
            billing_account_id,
        ],
        dry_run=dry_run,
    )


def get_enabled_services(project_id: str, dry_run: bool = False) -> list[str]:
    """Get list of enabled services for a project."""
    if dry_run:
        return []

    output = run_gcloud_command(
        ["gcloud", "services", "list", "--project", project_id, "--format=json"]
    )
    enabled = []
    for service in _parse_json(output, list):
        match service:
            case {"state": "ENABLED", "config": {"name": str(name)}} if name:
                enabled.append(name)
            case {"state": "DISABLED"}:
                continue
            case _:
                raise GcloudError("Invalid service from gcloud")
    return enabled


def enable_service(project_id: str, service: str, dry_run: bool = False) -> None:
    """Enable a service on a project."""
    run_gcloud_command(
        ["gcloud", "services", "enable", service, "--project", project_id],
        dry_run=dry_run,
    )


def get_service_accounts(project_id: str, dry_run: bool = False) -> list[dict[str, Any]]:
    """Get list of service accounts in a project."""
    if dry_run:
        return []

    output = run_gcloud_command(
        ["gcloud", "iam", "service-accounts", "list", "--project", project_id, "--format=json"]
    )
    accounts = _parse_json(output, list)
    for account in accounts:
        if not (
            isinstance(account, dict)
            and isinstance(account.get("email"), str)
            and isinstance(account.get("displayName", ""), str)
        ):
            raise GcloudError("Invalid service account from gcloud")
    return accounts


def get_custom_service_accounts(project_id: str, dry_run: bool = False) -> list[dict[str, Any]]:
    """Get user-created service accounts, leaving out the Google-managed ones."""
    return [
        account
        for account in get_service_accounts(project_id, dry_run)
        if account["email"].endswith(".iam.gserviceaccount.com")
        and not re.match(r"firebase-adminsdk-[a-z0-9]+@", account["email"])
        and not any(p in account["email"] for p in MANAGED_SERVICE_ACCOUNT_PATTERNS)
    ]


def create_service_account(
    project_id: str, account_id: str, display_name: str, dry_run: bool = False
) -> None:
    """Create a service account in a project."""
    run_gcloud_command(
        [
            "gcloud",
            "iam",
            "service-accounts",
            "create",
            account_id,
            "--project",
            project_id,
            "--display-name",
            display_name,
        ],
        dry_run=dry_run,
    )


def get_oauth_guide(project_id: str) -> str:
    """Return the OAuth setup guide for a project."""
    return f"""
OAUTH SETUP FOR YTRIX
=====================

Project: {project_id}

1. CONFIGURE OAUTH CONSENT SCREEN

   Open: https://console.cloud.google.com/apis/credentials/consent?project={project_id}

   - Choose "External" user type (or "Internal" if using Google Workspace)
   - App name: "ytrix" (or any name you prefer)
   - User support email: your email
   - Developer contact: your email
   - Click "Save and Continue" through all screens
   - Add your email as a test user

2. CREATE OAUTH CREDENTIALS

   Open: https://console.cloud.google.com/apis/credentials?project={project_id}

   - Click "Create Credentials" → "OAuth client ID"
   - Application type: "Desktop app"
   - Name: "ytrix" (or any name)
   - Click "Create"
   - Copy the Client ID and Client Secret

3. UPDATE YTRIX CONFIG

   Edit ~/.ytrix/config.toml and add:

   [[projects]]
   name = "{project_id}"
   client_id = "YOUR_CLIENT_ID.apps.googleusercontent.com"
   client_secret = "YOUR_CLIENT_SECRET"

4. AUTHENTICATE

   Run: ytrix projects_auth {project_id}

   This opens a browser for OAuth authorization.

5. VERIFY

   Run: ytrix projects

   You should see {project_id} listed with quota status.
"""
