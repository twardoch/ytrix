"""Rich dashboard for quota visualization."""
# this_file: ytrix/dashboard.py

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from rich.panel import Panel
from rich.table import Table
from rich.text import Text


def get_time_until_reset() -> str:
    """Calculate time until midnight Pacific Time when quota resets.

    Returns:
        Human-readable time string (e.g., "5h 23m")
    """
    pacific = ZoneInfo("America/Los_Angeles")
    now = datetime.now(pacific)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    delta = midnight - now
    hours, remainder = divmod(int(delta.total_seconds()), 3600)
    minutes, _ = divmod(remainder, 60)
    return f"{hours}h {minutes}m"


def create_quota_dashboard(
    project_name: str,
    quota_group: str,
    used: int,
    limit: int,
    operations: dict[str, tuple[int, int]] | None = None,
) -> Panel:
    """Create rich dashboard panel for quota visualization.

    Args:
        project_name: Active project name
        quota_group: Project's quota group (e.g., "personal", "work")
        used: Quota units consumed
        limit: Daily quota limit
        operations: Dict mapping operation name to (count, units) tuple

    Returns:
        Rich Panel with formatted dashboard
    """
    if operations is None:
        operations = {}

    # Calculate percentage and color
    percentage = (used / limit) * 100 if limit > 0 else 0
    if percentage < 80:
        bar_color = "green"
        status_color = "green"
        status_text = "ACTIVE"
    elif percentage < 95:
        bar_color = "yellow"
        status_color = "yellow"
        status_text = "WARNING"
    else:
        bar_color = "red"
        status_color = "red"
        status_text = "CRITICAL"

    # Build the dashboard content
    content = Text()

    # Header
    content.append("Project: ")
    content.append(project_name, style="bold")
    content.append(f" ({quota_group})                    Status: ")
    content.append(status_text, style=f"bold {status_color}")
    content.append("\n\n")

    # Progress bar
    content.append("Daily Quota Usage\n", style="bold")
    filled = int((percentage / 100) * 40)
    empty = 40 - filled
    content.append("█" * filled, style=bar_color)
    content.append("░" * empty, style="dim")
    content.append(f"  {used:,} / {limit:,} ({percentage:.1f}%)\n\n")

    # Remaining capacity
    remaining = limit - used
    if remaining > 0:
        content.append("Remaining Capacity: ", style="dim")
        content.append(f"{remaining // 50} playlist creates", style="cyan")
        content.append(" OR ", style="dim")
        content.append(f"{remaining // 50} video operations\n", style="cyan")
    else:
        content.append("Quota exhausted - no operations possible\n", style="red")

    content.append("Quota resets in: ", style="dim")
    content.append(get_time_until_reset(), style="bold")
    content.append(" (midnight PT)\n", style="dim")

    return Panel(
        content,
        title="[bold]ytrix Quota Dashboard[/bold]",
        border_style="blue",
    )


def create_operations_table(operations: dict[str, tuple[int, int]]) -> Table:
    """Create table of today's operations.

    Args:
        operations: Dict mapping operation name to (count, units) tuple

    Returns:
        Rich Table with operation breakdown
    """
    table = Table(title="Today's Operations", box=None, show_header=True, header_style="bold")
    table.add_column("Operation")
    table.add_column("Count", justify="right")
    table.add_column("Units", justify="right")
    table.add_column("Note", style="dim")

    for op_name, (count, units) in operations.items():
        note = "(via yt-dlp: FREE)" if "Read" in op_name and units == 0 else ""
        table.add_row(op_name, str(count), str(units), note)

    return table
