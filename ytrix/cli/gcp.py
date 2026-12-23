"""Google Cloud project commands."""
# this_file: ytrix/cli/gcp.py

from typing import Any

from ytrix import gcptrix
from ytrix.cli.base import BaseCLI, console


class GcpCLI(BaseCLI):
    """Set up and inspect Google Cloud projects."""

    def _gcp_message(self, message: str) -> None:
        if not self._json:
            console.print(message)

    def _gcp_failure(
        self, step: str, message: str, *, prefix: str = "", hint: str = ""
    ) -> dict[str, Any] | None:
        if self._json:
            return self._output({"success": False, "error": message, "failed": [step]})
        return self._fail(message, prefix=prefix, hint=hint)

    def _gcloud_account(self, *, login_hint: bool = True) -> str | dict[str, Any] | None:
        """Return the active account or the command failure to return to Fire."""
        if not gcptrix.check_gcloud_installed():
            return self._gcp_failure(
                "gcloud",
                "gcloud CLI not found. Install from https://cloud.google.com/sdk/docs/install",
            )
        try:
            return str(gcptrix.check_authentication()["account"])
        except gcptrix.AuthenticationError as e:
            hint = "Run 'gcloud auth login' to authenticate" if login_hint else ""
            return self._gcp_failure("authentication", str(e), hint=hint)

    def gcp_clone(
        self,
        source_project: str,
        suffix: str,
        dry_run: bool = False,
        skip_labels: bool = False,
        skip_service_accounts: bool = False,
    ) -> dict[str, Any] | None:
        """Clone a Google Cloud project for YouTube API quota expansion.

        Creates a new GCP project based on the source project, copying labels,
        enabled services, billing configuration, and custom service accounts.

        Requires gcloud CLI installed and authenticated.

        Args:
            source_project: Source GCP project ID to clone
            suffix: Suffix for new project (creates {source}-{suffix})
            dry_run: Show what would be done without making changes
            skip_labels: Skip copying project labels
            skip_service_accounts: Skip cloning service accounts

        Example:
            ytrix gcp_clone my-youtube-project 2 --dry-run
            ytrix gcp_clone ytrix-main backup
        """
        new_project_id = f"{source_project}-{suffix}"

        self._gcp_message("[bold]Cloning GCP project[/bold]")
        self._gcp_message(f"  Source: {source_project}")
        self._gcp_message(f"  Target: {new_project_id}")
        if dry_run:
            self._gcp_message("  [yellow]DRY RUN - no changes will be made[/yellow]")

        account = self._gcloud_account()
        if not isinstance(account, str):
            return account
        self._gcp_message(f"  Authenticated as: {account}")

        # Check source project access
        if not gcptrix.check_project_permissions(source_project, dry_run):
            return self._gcp_failure("source_access", f"Cannot access project: {source_project}")

        # Check if target exists
        try:
            if gcptrix.project_exists(new_project_id, dry_run):
                raise gcptrix.GcloudError(f"Project already exists: {new_project_id}")
        except gcptrix.GcloudError as e:
            return self._gcp_failure("check_target", str(e))

        # Get source project info
        try:
            project_info = gcptrix.get_project_info(source_project, dry_run)
            parent = project_info.get("parent")
        except gcptrix.GcloudError as e:
            return self._gcp_failure("source_info", str(e), prefix="Failed to get project info: ")

        # Create project
        try:
            gcptrix.create_project(new_project_id, parent, dry_run)
            if not dry_run:
                self._gcp_message(f"[green]Created project: {new_project_id}[/green]")
        except gcptrix.GcloudError as e:
            return self._gcp_failure("create_project", str(e), prefix="Failed to create project: ")

        resources = self._copy_resources(
            source_project, new_project_id, dry_run, skip_labels, skip_service_accounts
        )

        if self._json:
            return self._output(
                {
                    "success": not resources["failed"],
                    "project_created": not dry_run,
                    **resources,
                    "source_project": source_project,
                    "new_project": new_project_id,
                    "dry_run": dry_run,
                }
            )

        if resources["failed"]:
            console.print(f"\n[yellow]Clone incomplete: {new_project_id}[/yellow]")
        else:
            console.print(f"\n[green]Clone complete: {new_project_id}[/green]")
        console.print(
            f"Console: https://console.cloud.google.com/home/dashboard?project={new_project_id}"
        )
        console.print("\n[yellow]Manual steps required:[/yellow]")
        console.print("  - Create OAuth credentials in the new project")
        console.print(
            "  - Add new project to ~/.ytrix/config.toml [[projects]] section", markup=False
        )
        console.print("  - Run 'ytrix projects_auth <name>' to authenticate")

        return None

    def _copy_resources(
        self,
        source_project: str,
        new_project_id: str,
        dry_run: bool,
        skip_labels: bool,
        skip_service_accounts: bool,
    ) -> dict[str, Any]:
        """Copy independent resources even if another step fails."""
        failed: list[str] = []
        labels_copied = 0
        billing_linked = False
        enabled: list[str] = []
        created: list[str] = []

        # Copy labels
        if not skip_labels:
            try:
                labels = gcptrix.get_project_labels(source_project, dry_run)
                if labels:
                    gcptrix.set_project_labels(new_project_id, labels, dry_run)
                    labels_copied = len(labels)
                    self._gcp_message(f"  Copied {len(labels)} labels")
            except gcptrix.GcloudError as e:
                failed.append("labels")
                self._gcp_message(f"[yellow]Warning: Could not copy labels: {e}[/yellow]")

        # Configure billing
        try:
            billing_info = gcptrix.get_billing_info(source_project, dry_run)
            if billing_info.get("billingEnabled"):
                billing_account = billing_info.get("billingAccountName", "").split("/")[-1]
                if not billing_account:
                    raise gcptrix.GcloudError("Missing billing account ID")
                gcptrix.link_billing(new_project_id, billing_account, dry_run)
                billing_linked = True
                self._gcp_message(f"  Linked billing account: {billing_account}")
        except gcptrix.GcloudError as e:
            failed.append("billing")
            self._gcp_message(f"[yellow]Warning: Could not configure billing: {e}[/yellow]")

        # Enable services
        try:
            services = gcptrix.get_enabled_services(source_project, dry_run)
            if services and not dry_run:
                self._gcp_message(f"  Enabling {len(services)} services...")
                for svc in services:
                    try:
                        gcptrix.enable_service(new_project_id, svc, dry_run)
                        enabled.append(svc)
                    except gcptrix.GcloudError as e:
                        failed.append(f"service:{svc}")
                        self._gcp_message(f"[yellow]Warning: Could not enable {svc}: {e}[/yellow]")
                self._gcp_message(f"  Enabled {len(enabled)} of {len(services)} services")
        except gcptrix.GcloudError as e:
            failed.append("services")
            self._gcp_message(f"[yellow]Warning: Could not enable services: {e}[/yellow]")

        # Clone service accounts
        if not skip_service_accounts:
            try:
                custom_sas = gcptrix.get_custom_service_accounts(source_project, dry_run)
                if custom_sas and not dry_run:
                    for sa in custom_sas:
                        email = sa.get("email", "")
                        account_id = email.split("@")[0]
                        display_name = sa.get("displayName", account_id)
                        try:
                            gcptrix.create_service_account(
                                new_project_id, account_id, display_name, dry_run
                            )
                            created.append(account_id)
                        except gcptrix.GcloudError as e:
                            failed.append(f"service_account:{account_id}")
                            self._gcp_message(
                                f"[yellow]Warning: Could not create {account_id}: {e}[/yellow]"
                            )
                    self._gcp_message(
                        f"  Created {len(created)} of {len(custom_sas)} service accounts"
                    )
            except gcptrix.GcloudError as e:
                failed.append("service_accounts")
                self._gcp_message(f"[yellow]Warning: Could not clone SAs: {e}[/yellow]")

        return {
            "labels_copied": labels_copied,
            "billing_linked": billing_linked,
            "enabled_services": enabled,
            "created_service_accounts": created,
            "failed": failed,
        }

    def gcp_inventory(self, project_id: str) -> dict[str, Any] | None:
        """Show inventory of resources in a GCP project.

        Displays project info, labels, billing, service accounts, and enabled services.
        Useful for understanding what a project contains before cloning.

        Requires gcloud CLI installed and authenticated.

        Args:
            project_id: GCP project ID to inspect

        Example:
            ytrix gcp_inventory my-youtube-project
        """
        account = self._gcloud_account(login_hint=False)
        if not isinstance(account, str):
            return account

        # Check project access
        if not gcptrix.check_project_permissions(project_id):
            return self._gcp_failure("source_access", f"Cannot access project: {project_id}")

        inventory = self._inventory(project_id)
        if self._json:
            return self._output({"success": True, **inventory})

        # Display inventory
        console.print(f"\n[bold]Project Inventory: {project_id}[/bold]")
        console.print(f"  Authenticated as: {account}")
        console.print()
        console.print("[bold]Project Info[/bold]")
        console.print(f"  ID:     {project_id}")
        console.print(f"  Number: {inventory.get('project_number', 'N/A')}")
        console.print(f"  Name:   {inventory.get('name', 'N/A')}")
        parent = inventory.get("parent")
        if parent:
            console.print(f"  Parent: {parent.get('type')} ({parent.get('id')})")

        console.print()
        console.print("[bold]Labels[/bold]")
        labels = inventory.get("labels", {})
        if labels:
            for k, v in labels.items():
                console.print(f"  {k}: {v}")
        else:
            console.print("  (none)")

        console.print()
        console.print("[bold]Billing[/bold]")
        if inventory.get("billing_enabled"):
            console.print(f"  Account: {inventory.get('billing_account')}")
        else:
            console.print("  Not enabled")

        console.print()
        console.print("[bold]Service Accounts[/bold]")
        sas = inventory.get("service_accounts", [])
        if sas:
            for sa in sas:
                console.print(f"  {sa}")
        else:
            console.print("  (none)")

        console.print()
        console.print("[bold]Enabled Services[/bold]")
        services = inventory.get("enabled_services", [])
        if services:
            for svc in sorted(services):
                console.print(f"  {svc}")
            console.print(f"  Total: {len(services)}")
        else:
            console.print("  (none)")

        return None

    @staticmethod
    def _inventory(project_id: str) -> dict[str, Any]:
        """Collect accessible resources, keeping defaults for restricted ones."""
        inventory: dict[str, Any] = {"project_id": project_id}

        try:
            info = gcptrix.get_project_info(project_id)
            inventory["project_number"] = info.get("projectNumber")
            inventory["name"] = info.get("name")
            inventory["parent"] = info.get("parent")
        except gcptrix.GcloudError:
            pass

        try:
            inventory["labels"] = gcptrix.get_project_labels(project_id)
        except gcptrix.GcloudError:
            inventory["labels"] = {}

        try:
            billing = gcptrix.get_billing_info(project_id)
            inventory["billing_enabled"] = billing.get("billingEnabled", False)
            inventory["billing_account"] = billing.get("billingAccountName", "").split("/")[-1]
        except gcptrix.GcloudError:
            inventory["billing_enabled"] = False

        try:
            sas = gcptrix.get_service_accounts(project_id)
            inventory["service_accounts"] = [sa.get("email") for sa in sas]
        except gcptrix.GcloudError:
            inventory["service_accounts"] = []

        try:
            inventory["enabled_services"] = gcptrix.get_enabled_services(project_id)
        except gcptrix.GcloudError:
            inventory["enabled_services"] = []

        return inventory

    def gcp_init(
        self,
        project_id: str,
        billing_account: str | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any] | None:
        """Create a new GCP project from scratch with YouTube API enabled.

        Creates a fresh GCP project (not cloning from an existing one), enables
        the YouTube Data API v3, and optionally links a billing account.

        Requires gcloud CLI installed and authenticated.

        Args:
            project_id: Unique project ID (e.g., 'my-ytrix-project')
            billing_account: Optional billing account ID to link
            dry_run: Show what would be done without making changes

        Example:
            ytrix gcp_init my-ytrix-project --dry-run
            ytrix gcp_init my-ytrix-project
            ytrix gcp_init my-ytrix-project --billing-account 012345-6789AB-CDEF01
        """
        account = self._gcloud_account()
        if not isinstance(account, str):
            return account
        self._gcp_message(f"[blue]Authenticated as: {account}[/blue]")

        # Check if project already exists
        try:
            if gcptrix.project_exists(project_id, dry_run):
                raise gcptrix.GcloudError(f"Project already exists: {project_id}")
        except gcptrix.GcloudError as e:
            return self._gcp_failure("check_target", str(e))

        self._gcp_message(f"[bold]Creating GCP project: {project_id}[/bold]")
        if dry_run:
            self._gcp_message("  [yellow]DRY RUN - no changes will be made[/yellow]")

        # Create project
        try:
            gcptrix.create_project(project_id, parent=None, dry_run=dry_run)
            if not dry_run:
                self._gcp_message(f"[green]Created project: {project_id}[/green]")
        except gcptrix.GcloudError as e:
            return self._gcp_failure("create_project", str(e), prefix="Failed to create project: ")

        # Link billing if provided
        failed: list[str] = []
        billing_linked = False
        if billing_account:
            try:
                gcptrix.link_billing(project_id, billing_account, dry_run)
                billing_linked = not dry_run
                if not dry_run:
                    self._gcp_message(f"  Linked billing account: {billing_account}")
            except gcptrix.GcloudError as e:
                failed.append("billing")
                self._gcp_message(f"[yellow]Warning: Could not link billing: {e}[/yellow]")

        # Enable YouTube API
        youtube_enabled = False
        try:
            gcptrix.enable_service(project_id, "youtube.googleapis.com", dry_run)
            if not dry_run:
                youtube_enabled = True
                self._gcp_message("  [green]YouTube Data API v3 enabled[/green]")
        except gcptrix.GcloudError as e:
            failed.append("service:youtube.googleapis.com")
            self._gcp_message(f"[yellow]Warning: Could not enable YouTube API: {e}[/yellow]")

        if self._json:
            return self._output(
                {
                    "success": not failed,
                    "project_id": project_id,
                    "project_created": not dry_run,
                    "dry_run": dry_run,
                    "billing_linked": billing_linked,
                    "youtube_enabled": youtube_enabled,
                    "failed": failed,
                }
            )

        if not dry_run:
            console.print(f"\n[green]Project created: {project_id}[/green]")
            console.print(
                f"Console: https://console.cloud.google.com/home/dashboard?project={project_id}"
            )

        console.print("\n[yellow]Next steps:[/yellow]")
        console.print(f"  Run: ytrix gcp_guide {project_id}")
        console.print("  to see OAuth setup instructions")

        return None

    def gcp_guide(self, project_id: str) -> dict[str, Any] | None:
        """Show OAuth setup guide for a GCP project.

        Prints step-by-step instructions for configuring OAuth consent screen,
        creating credentials, and adding the project to ytrix config.

        Args:
            project_id: GCP project ID to show guide for

        Example:
            ytrix gcp_guide my-ytrix-project
            ytrix gcp_guide fontlabtv-c1
        """
        guide = gcptrix.get_oauth_guide(project_id)

        if self._json:
            return self._output(
                {
                    "project_id": project_id,
                    "consent_url": f"https://console.cloud.google.com/apis/credentials/consent?project={project_id}",
                    "credentials_url": f"https://console.cloud.google.com/apis/credentials?project={project_id}",
                    "guide": guide,
                }
            )

        print(guide)
        return None
