"""YouTube base commands."""
# this_file: ytrix/cli/base.py

import json
from pathlib import Path
from typing import Any

from rich.console import Console

from ytrix import __version__, api, quota
from ytrix.config import Config, get_config_dir
from ytrix.logging import configure_logging, logger
from ytrix.projects import ProjectManager, get_project_manager

console = Console()


def read_playlist_lines(path: Path) -> list[str]:
    """Read playlist IDs or URLs, ignoring blank lines and comments."""
    lines = path.read_text().strip().split("\n")
    entries = [line.strip() for line in lines if line.strip() and not line.startswith("#")]
    if not entries:
        raise ValueError("No playlist URLs found in file")
    return entries


class BaseCLI:
    """Shared command options and output."""

    def __init__(
        self,
        verbose: bool = False,
        json_output: bool = False,
        throttle: int = 200,
        project: str | None = None,
        quota_group: str | None = None,
        quiet: bool = False,
    ) -> None:
        """Initialize CLI with options.

        Args:
            verbose: Enable debug logging
            json_output: Output results as JSON instead of human-readable text
            throttle: Milliseconds between API write calls (default 200, 0 to disable)
            project: Force using a specific project for API calls (multi-project setup)
            quota_group: Restrict context switching to projects in this quota group
            quiet: Suppress non-essential output (progress bars still shown)
        """
        configure_logging(verbose)
        self._json = json_output
        self._project = project
        self._quota_group = quota_group
        self._quiet = quiet
        self._manager: ProjectManager | None = None
        # Set API throttle delay
        api.set_throttle_delay(throttle)
        logger.debug(
            "ytrix: verbose={}, json={}, quiet={}, throttle={}ms, project={}, group={}",
            verbose,
            json_output,
            quiet,
            throttle,
            project,
            quota_group,
        )
        # Show ToS reminder on first run after update
        self._check_tos_reminder()

    @property
    def _should_print(self) -> bool:
        """Return True if human-readable output should be printed."""
        return not self._json and not self._quiet

    def _output(self, data: dict[str, Any]) -> dict[str, Any] | None:
        """Output result as JSON or print nothing (human output already printed)."""
        if self._json:
            print(json.dumps(data, indent=2))
        return data if self._json else None

    def _fail(self, message: str, *, prefix: str = "", hint: str = "") -> dict[str, Any] | None:
        """Report a command failure in the selected output format."""
        if self._json:
            return self._output({"success": False, "error": message})
        console.print(f"[red]{prefix}{message}[/red]")
        if hint:
            console.print(hint)
        return None

    def _check_tos_reminder(self) -> None:
        """Show ToS reminder on first run or after version update."""
        if self._json:
            return  # Skip for JSON output mode

        config_dir = get_config_dir()
        version_file = config_dir / ".last_version"

        # Check if this is a new version or first run
        last_version = ""
        if version_file.exists():
            last_version = version_file.read_text().strip()

        if last_version != __version__:
            self._show_tos_reminder()
            version_file.write_text(__version__)

    def _show_tos_reminder(self) -> None:
        """Display ToS compliance reminder for multi-project setups."""
        console.print()
        console.print("[bold yellow]📋 Multi-Project ToS Reminder[/bold yellow]")
        console.print()
        console.print(
            "If you use multiple GCP projects, please ensure compliance with\n"
            "Google's Terms of Service (Section III.D.1.c):"
        )
        console.print()
        console.print(
            "  [dim]• Each project should serve a distinct purpose (e.g., personal vs client)[/dim]"
        )
        console.print("  [dim]• Do NOT use multiple projects to circumvent quota limits[/dim]")
        console.print("  [dim]• Use --quota-group to group projects by purpose[/dim]")
        console.print()
        console.print(
            "[dim]Quota increase requests: "
            "https://support.google.com/youtube/contact/yt_api_form[/dim]"
        )
        console.print()

    def _get_youtube_client(self, config: Config) -> Any:
        """Get YouTube API client, using ProjectManager for multi-project configs.

        If --project was specified, selects that project.
        If --quota-group was specified, selects from that group.
        If multi-project config exists, uses ProjectManager for automatic rotation.
        Falls back to legacy single-project mode only if no multi-project config.
        """
        manager = get_project_manager(config)
        self._manager = manager  # Store for quota rotation in batch operations
        quota.get_tracker().on_record = manager.record_quota

        if self._project:
            manager.select_project(self._project)
            return manager.get_client()

        if self._quota_group:
            manager.select_context(quota_group=self._quota_group)
            return manager.get_client()

        # Use ProjectManager for multi-project configs (enables auto-rotation)
        if config.is_multi_project:
            logger.debug(
                "Using ProjectManager for multi-project config (project: {})",
                manager.current_project.name,
            )
            return manager.get_client()

        # Legacy single-project mode
        return api.get_youtube_client(config)
