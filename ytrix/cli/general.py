"""General CLI commands."""
# this_file: ytrix/cli/general.py

import json
import re
import tomllib
from importlib import resources
from pathlib import Path
from typing import Any

from ytrix import __version__, cache, dashboard, quota
from ytrix.cli.base import BaseCLI, console
from ytrix.config import Config, get_config_dir, get_token_path, load_config
from ytrix.projects import get_project_manager


def _mask_config(value: Any, key: str = "") -> Any:
    """Redact credential fields and URLs with embedded credentials at any depth."""
    if re.search("secret|pass|token|key|credential", key, re.IGNORECASE):
        return "<hidden>"
    if isinstance(value, dict):
        return {name: _mask_config(item, name) for name, item in value.items()}
    if isinstance(value, list):
        return [_mask_config(item) for item in value]
    if isinstance(value, str) and ":" in value and "@" in value:
        return "<hidden>"
    return value


class GeneralCLI(BaseCLI):
    """Show help, configuration, cache and quota information."""

    def version(self) -> None:
        """Show ytrix version."""
        if self._json:
            self._output({"version": __version__})
        else:
            console.print(f"ytrix {__version__}", highlight=False)

    def help(self) -> None:
        """Show available commands and usage.

        For detailed help on a specific command, use:
            ytrix <command> --help

        Example:
            ytrix help
            ytrix plist2mlist --help
        """
        console.print("[bold]ytrix[/bold] - YouTube playlist management\n")
        console.print("[bold]Core Commands:[/bold]")
        console.print("  plist2mlist    Copy external playlist to my channel")
        console.print("  plists2mlist   Merge multiple playlists from file")
        console.print("  plist2mlists   Split playlist by channel or year")
        console.print("  plists2mlists  Batch copy playlists with journaling")
        console.print()
        console.print("[bold]YAML Operations:[/bold]")
        console.print("  mlists2yaml    Export all my playlists to YAML")
        console.print("  yaml2mlists    Apply YAML edits to my playlists")
        console.print("  mlist2yaml     Export single playlist to YAML")
        console.print("  yaml2mlist     Apply YAML edits to single playlist")
        console.print()
        console.print("[bold]Info & Listing:[/bold]")
        console.print("  ls             List playlists on my channel")
        console.print("  plist2info     Extract playlist info with transcripts")
        console.print("  plists2info    Batch extract playlist info")
        console.print()
        console.print("[bold]Project Management:[/bold]")
        console.print("  projects       Show configured GCP projects")
        console.print("  projects_add   Add new project interactively")
        console.print("  projects_auth  Authenticate a project")
        console.print("  projects_select Select active project")
        console.print("  gcp_init       Create new GCP project from scratch")
        console.print("  gcp_clone      Clone GCP project for quota expansion")
        console.print("  gcp_inventory  Show GCP project resources")
        console.print("  gcp_guide      Show OAuth setup guide for a project")
        console.print()
        console.print("[bold]Utilities:[/bold]")
        console.print("  config         Show/setup configuration")
        console.print("  quota_status   Show API quota usage")
        console.print("  cache_stats    Show cache statistics")
        console.print("  cache_clear    Clear cached data")
        console.print("  journal_status Show batch operation status")
        console.print("  version        Show version")
        console.print()
        console.print("[bold]Global Flags:[/bold]")
        console.print("  --verbose      Enable debug logging")
        console.print("  --json-output  Output as JSON")
        console.print("  --throttle N   Milliseconds between API calls (default: 200)")
        console.print("  --project NAME Use specific GCP project")
        console.print()
        console.print("For detailed help: [cyan]ytrix <command> --help[/cyan]")

    def _active_token_path(self, data: dict[str, Any]) -> Path:
        """Resolve the same credentials as an API command without selecting a project."""
        if not data.get("projects"):
            return get_token_path()
        config = Config.model_validate(data)
        if self._project is not None:
            return get_token_path(config.get_project(self._project).name)
        if self._quota_group is not None:
            return get_token_path(
                get_project_manager(config).matching_project(self._quota_group).name
            )
        if config.oauth and not config.is_multi_project:
            return get_token_path()
        return get_token_path(get_project_manager(config).current_project.name)

    def config(self) -> dict[str, Any] | None:
        """Show configuration status and setup instructions.

        Displays:
            - Config file path
            - Current config (if exists)
            - Setup guide (if not configured)

        Example:
            ytrix config
        """
        config_path = get_config_dir() / "config.toml"
        exists = config_path.exists()
        try:
            data = tomllib.loads(config_path.read_text(encoding="utf-8")) if exists else {}
        except ValueError:
            return self._fail("Cannot parse config.toml. Check the TOML syntax and UTF-8 encoding.")
        try:
            token_path = self._active_token_path(data)
        except ValueError:
            return self._fail("Cannot resolve the active project. Check config.toml and flags.")
        content = json.dumps(_mask_config(data), indent=2, default=str)

        if self._json:
            result: dict[str, Any] = {
                "config_path": str(config_path),
                "config_exists": exists,
                "token_path": str(token_path),
                "token_exists": token_path.exists(),
            }
            if exists:
                result["config_content"] = content
            return self._output(result)

        console.print(f"[bold]Config path:[/bold] {config_path}")
        console.print(f"[bold]Token path:[/bold] {token_path}")
        console.print()

        if exists:
            console.print("[green]Config file exists[/green]")
            console.print()
            console.print(content, markup=False)
            console.print()
            if token_path.exists():
                console.print("[green]OAuth token cached[/green]")
            else:
                console.print("[yellow]No OAuth token yet (run a command to authorize)[/yellow]")
        else:
            console.print("[red]Config file not found[/red]")
            console.print()
            console.print("[bold]Setup guide:[/bold]")
            console.print()
            # Read bundled SETUP.txt
            try:
                setup_text = resources.files("ytrix").joinpath("SETUP.txt").read_text()
                print(setup_text)  # Use print() to avoid Rich markup interpretation
            except Exception:
                console.print("  See: https://github.com/twardoch/ytrix for setup instructions")
        return None

    def cache_stats(self) -> dict[str, Any] | None:
        """Show cache statistics.

        Displays cache location, size, and entry counts.

        Example:
            ytrix cache_stats
            ytrix --json-output cache_stats
        """
        stats = cache.get_cache_stats()

        if self._json:
            return self._output(stats)

        console.print(f"[bold]Cache path:[/bold] {stats['path']}")
        if "size_mb" in stats:
            console.print(f"[bold]Cache size:[/bold] {stats['size_mb']} MB")
        console.print()

        for table in ["playlists", "videos", "playlist_videos", "channel_playlists"]:
            info = stats.get(table, {})
            console.print(f"  {table}: {info.get('valid', 0)} valid / {info.get('total', 0)} total")

        return None

    def cache_clear(self, expired_only: bool = False) -> dict[str, Any] | None:
        """Clear cached data.

        Args:
            expired_only: Only clear expired entries (default: clear all)

        Example:
            ytrix cache_clear              # Clear all cache
            ytrix cache_clear --expired-only  # Only clear expired entries
        """
        if expired_only:
            deleted = cache.clear_expired()
            msg = f"Cleared {deleted} expired cache entries"
        else:
            deleted = cache.clear_cache()
            msg = f"Cleared {deleted} cache entries"

        if self._json:
            return self._output({"deleted": deleted, "expired_only": expired_only})

        console.print(f"[green]{msg}[/green]")
        return None

    def quota_status(self, all_projects: bool = False) -> dict[str, Any] | None:
        """Show API quota usage with rich dashboard.

        Displays quota units consumed, remaining capacity, and time until reset
        using a visual dashboard with progress bar.

        Args:
            all_projects: Show quota for all configured projects (default: False)

        The dashboard tracks this session. Per-project totals include previous
        sessions since midnight Pacific time.

        Example:
            ytrix quota_status
            ytrix quota_status --all-projects
            ytrix --json-output quota_status
        """
        summary = quota.get_quota_summary()
        reset_time = quota.get_time_until_reset()

        if self._json:
            output: dict[str, Any] = dict(summary)
            output["reset_in"] = reset_time
            if all_projects:
                try:
                    config = load_config()
                except FileNotFoundError:
                    output["projects"] = []
                else:
                    output["projects"] = get_project_manager(config).status_summary()
            return self._output(output)

        used = int(summary["used"])
        limit = int(summary["limit"])
        ops: dict[str, int] = summary.get("operations", {})

        # Get project context
        config = load_config()
        manager = get_project_manager(config)
        try:
            active = manager.current_project
            project_name = active.name
            quota_group = active.quota_group
        except ValueError:
            project_name = "default"
            quota_group = "default"

        # Build operations dict for dashboard (name -> (count, units))
        ops_with_units: dict[str, tuple[int, int]] = {}
        for op, count in ops.items():
            unit_cost = quota.QUOTA_COSTS.get(op, 50)
            ops_with_units[op] = (count, count * unit_cost)

        # Display rich dashboard
        panel = dashboard.create_quota_dashboard(
            project_name=project_name,
            quota_group=quota_group,
            used=used,
            limit=limit,
            operations=ops_with_units,
        )
        console.print(panel)

        # Show operations table if any
        if ops_with_units:
            table = dashboard.create_operations_table(ops_with_units)
            console.print(table)

        # Show all projects if requested
        if all_projects:
            console.print()
            proj_summary = manager.status_summary()
            console.print("[bold]All Projects:[/bold]")
            for proj in proj_summary:
                marker = "[green]ACTIVE[/green]" if proj.get("current") else ""
                console.print(
                    f"  {proj['name']} ({proj.get('quota_group', 'default')}): "
                    f"{proj.get('quota_used', 0):,} / {proj.get('quota_limit', 10000):,} {marker}"
                )

        # Show warning if needed
        warning = quota.get_tracker().check_and_warn()
        if warning:
            console.print()
            console.print(f"[yellow]{warning}[/yellow]")

        return None
