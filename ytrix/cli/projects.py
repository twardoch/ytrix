"""Project selection and authentication commands."""
# this_file: ytrix/cli/projects.py

import json
from typing import Any

from pydantic import ValidationError
from rich.console import Console
from rich.prompt import Prompt

from ytrix import quota
from ytrix.auth import load_credentials
from ytrix.cli.base import BaseCLI, console
from ytrix.config import (
    Config,
    ProjectConfig,
    get_config_dir,
    get_token_path,
    load_config,
    write_text_atomic,
)
from ytrix.projects import ProjectStatus, get_project_manager


class ProjectsCLI(BaseCLI):
    """Commands for projects."""

    def projects(self) -> dict[str, Any] | None:
        """Show configured projects and quota status.

        Displays all configured GCP projects, their quota usage,
        and which project is currently active.

        Example:
            ytrix projects
            ytrix --json-output projects
        """
        config = load_config()
        manager = get_project_manager(config)

        summary = manager.status_summary()

        if self._json:
            return self._output({"projects": summary})

        console.print("[bold]Configured Projects[/bold]")
        console.print()

        # Group projects by quota_group
        groups: dict[str, list[ProjectStatus]] = {}
        for proj in summary:
            group = str(proj.get("quota_group", "default"))
            if group not in groups:
                groups[group] = []
            groups[group].append(proj)

        for group_name, projects in sorted(groups.items()):
            console.print(f"[dim]── {group_name} ──[/dim]")
            for proj in projects:
                name = proj["name"]
                current = proj["current"]
                used = proj["quota_used"]
                remaining = proj["quota_remaining"]
                limit = proj["quota_limit"]
                exhausted = proj["is_exhausted"]
                env = proj.get("environment", "prod")

                # Active marker and status
                marker = "[green]→[/green] " if current else "  "
                active_tag = "[ACTIVE] " if current else ""
                status = "[red](exhausted)[/red]" if exhausted else ""
                env_tag = f"[dim][{env}][/dim] " if env != "prod" else ""

                console.print(f"{marker}[bold]{name}[/bold] {active_tag}{env_tag}{status}")

                # Quota bar visualization
                pct = (used / limit * 100) if limit > 0 else 0
                if pct >= 90:
                    bar_color = "red"
                elif pct >= 70:
                    bar_color = "yellow"
                else:
                    bar_color = "green"
                console.print(
                    f"    Quota: [{bar_color}]{used:,}[/{bar_color}] / {limit:,} "
                    f"({remaining:,} remaining)"
                )
            console.print()

        # Footer with time until reset
        reset_time = quota.get_time_until_reset()
        console.print(f"[dim]Quota resets in {reset_time} (midnight PT)[/dim]")
        console.print(
            "[dim]Request increase: https://support.google.com/youtube/contact/yt_api_form[/dim]"
        )

        return None

    def projects_auth(self, name: str | None = None) -> dict[str, Any] | None:
        """Authenticate the API account or request fresh consent for a named project.

        Args:
            name: Project to reauthorize. Omit to use the usual API selection.
        """
        config = load_config()
        manager = get_project_manager(config)
        project = self._select_project(config, manager, name)
        label = project.name if project else "default"
        token = get_token_path(label if project and config.projects else None)

        if not self._json:
            console.print(f"[blue]Authenticating project '{label}'...[/blue]")

        try:
            load_credentials(token, project or config.oauth, force=name is not None)
        except Exception as e:
            if self._json:
                return self._output({"project": label, "authenticated": False, "error": str(e)})
            console.print(f"[red]Authentication failed: {e}[/red]")
            return None

        if self._json:
            return self._output({"project": label, "authenticated": True})
        console.print(f"[green]Project '{label}' authenticated successfully[/green]")
        return None

    def projects_select(self, name: str) -> dict[str, Any] | None:
        """Select a project as the active project.

        Args:
            name: Project name to select

        Example:
            ytrix projects_select backup
        """
        config = load_config()
        manager = get_project_manager(config)

        try:
            manager.select_project(name)
            result = {"selected": name, "success": True}
            if config.oauth and len(config.projects or ()) == 1:
                result["warning"] = f"Commands still default to [oauth]. Use --project {name}."
            if self._json:
                return self._output(result)

            console.print(f"[green]Selected project '{name}'[/green]")
            if "warning" in result:
                console.print(result["warning"], style="yellow", markup=False)

        except ValueError as e:
            if self._json:
                return self._output(
                    {
                        "selected": name,
                        "success": False,
                        "error": str(e),
                    }
                )
            console.print(f"[red]{e}[/red]")

        return None

    def projects_add(self, name: str) -> dict[str, Any] | None:
        """Add a new GCP project to ytrix configuration.

        Guides through adding a new project by prompting for OAuth client ID
        and client secret. After adding, run 'projects_auth <name>' to authenticate.

        Args:
            name: Name for the new project (used in config)

        Example:
            ytrix projects_add backup
            ytrix projects_add secondary
        """
        import tomllib

        config_dir = get_config_dir()
        config_file = config_dir / "config.toml"

        # Check if config exists
        if not config_file.exists():
            return self._fail(
                f"Config file not found: {config_file}",
                hint="Run a command first to create the default config",
            )

        try:
            config_text = config_file.read_text(encoding="utf-8")
            config = Config.model_validate(tomllib.loads(config_text))
        except (ValueError, OSError):
            return self._fail("Invalid or unreadable config.toml")

        existing_projects = config.projects or []
        if any(proj.name == name for proj in existing_projects):
            return self._fail(f"Project '{name}' already exists in config")

        ui = Console(stderr=True) if self._json else console
        ui.print(f"[bold]Adding new project: {name}[/bold]")
        ui.print()
        ui.print("You need OAuth credentials from Google Cloud Console:")
        ui.print("  1. Go to https://console.cloud.google.com/apis/credentials")
        ui.print("  2. Create or select an OAuth 2.0 Client ID (Desktop app)")
        ui.print("  3. Copy the Client ID and Client Secret")
        ui.print()

        # Prompt for credentials
        try:
            client_id = Prompt.ask("Client ID", console=ui).strip()
            if not client_id:
                return self._fail("Client ID is required")

            client_secret = Prompt.ask("Client Secret", password=True, console=ui).strip()
            if not client_secret:
                return self._fail("Client Secret is required")
        except (KeyboardInterrupt, EOFError):
            ui.print("\n[yellow]Cancelled[/yellow]")
            return None

        options = self._project_options(ui, existing_projects)
        if options is None:
            return None
        quota_group, environment, priority = options

        try:
            project = ProjectConfig(
                name=name,
                client_id=client_id,
                client_secret=client_secret,
                quota_group=quota_group,
                environment=environment,
                priority=priority,
            )
            # TOML forbids literal DEL and JSON's surrogate-pair escapes.
            fields = "\n".join(
                f"{key} = {json.dumps(value, ensure_ascii=False)}" for key, value in project
            ).replace("\x7f", r"\u007f")
            proposed = f"{config_text}\n[[projects]]\n{fields}\n"
            Config.model_validate(tomllib.loads(proposed))
            if config_file.read_text(encoding="utf-8") != config_text:
                return self._fail("config.toml changed during setup. Run projects_add again.")
            write_text_atomic(config_file, proposed)
        except ValidationError as e:
            return self._fail(e.errors()[0]["msg"])
        except tomllib.TOMLDecodeError:
            return self._fail(
                "Cannot append to an inline projects array. Use array-of-tables syntax instead."
            )
        except OSError as e:
            return self._fail(f"Could not update config.toml: {e}")

        if self._json:
            return self._output(
                {
                    "success": True,
                    "name": name,
                    "quota_group": quota_group,
                    "environment": environment,
                    "priority": priority,
                    "message": f"Project '{name}' added. Run 'ytrix projects_auth {name}'.",
                }
            )

        console.print(f"\n[green]Project '{name}' added to config[/green]")
        console.print(f"  Quota group: {quota_group}")
        console.print(f"  Environment: {environment}")
        console.print(f"  Priority: {priority}")
        console.print(f"\nNext step: ytrix projects_auth {name}")

        return None

    @staticmethod
    def _project_options(
        ui: Console, existing_projects: list[ProjectConfig]
    ) -> tuple[str, str, int] | None:
        """Prompt for quota settings and confirm unusually large groups."""
        # Prompt for quota_group (ToS compliance)
        ui.print()
        ui.print("[bold]Quota Group Configuration[/bold]")
        ui.print(
            "[dim]Projects in the same quota_group can switch automatically "
            "on quota exhaustion.[/dim]"
        )
        ui.print(
            "[dim]Use different groups for different purposes (e.g., personal, client-a).[/dim]"
        )
        ui.print()

        try:
            quota_group = ui.input("Quota group [default]: ", markup=False).strip() or "default"
            environment = (
                ui.input("Environment (dev/staging/prod) [prod]: ", markup=False).strip() or "prod"
            )
            priority_str = (
                ui.input("Priority (lower = higher priority) [0]: ", markup=False).strip() or "0"
            )
            try:
                priority = max(0, int(priority_str))
            except ValueError:
                priority = 0
        except (KeyboardInterrupt, EOFError):
            ui.print("\n[yellow]Cancelled[/yellow]")
            return None

        # Validate: warn if too many projects in same quota_group
        projects_in_group = [p for p in existing_projects if p.quota_group == quota_group]
        if len(projects_in_group) >= 5:
            ui.print()
            ui.print(
                f"[yellow]Warning: You already have {len(projects_in_group)} projects "
                f"in quota_group '{quota_group}'.[/yellow]"
            )
            ui.print(
                "[yellow]Having many projects in the same group may violate Google's ToS "
                "if used to circumvent quota limits.[/yellow]"
            )
            ui.print(
                "[dim]Consider using different quota_groups for truly different purposes.[/dim]"
            )
            ui.print()
            try:
                confirm = ui.input("Continue anyway? [y/N]: ", markup=False).strip().lower()
                if confirm not in ("y", "yes"):
                    ui.print("[yellow]Cancelled[/yellow]")
                    return None
            except (KeyboardInterrupt, EOFError):
                ui.print("\n[yellow]Cancelled[/yellow]")
                return None

        # Validate environment
        if environment not in ("dev", "staging", "prod"):
            ui.print(f"[yellow]Invalid environment '{environment}', using 'prod'[/yellow]")
            environment = "prod"

        return quota_group, environment, priority
