"""Tests for dashboard.py."""
# this_file: tests/test_dashboard.py

from datetime import datetime, timedelta
from io import StringIO
from zoneinfo import ZoneInfo

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from ytrix import dashboard


class TestGetTimeUntilReset:
    """Tests for get_time_until_reset()."""

    def test_returns_string_format(self):
        """Result is in 'Xh Ym' format."""
        result = dashboard.get_time_until_reset()
        assert "h" in result
        assert "m" in result

    def test_time_is_positive(self):
        """Time until reset is always positive (same day or next day)."""
        result = dashboard.get_time_until_reset()
        # Parse the result
        parts = result.replace("h", "").replace("m", "").split()
        hours = int(parts[0])
        minutes = int(parts[1])
        # Should be less than 24 hours
        assert 0 <= hours <= 23
        assert 0 <= minutes <= 59

    def test_returns_time_until_midnight_pt(self):
        """Verify calculation against expected midnight PT."""
        pacific = ZoneInfo("America/Los_Angeles")
        now = datetime.now(pacific)
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        expected_delta = midnight - now
        expected_hours = int(expected_delta.total_seconds()) // 3600

        result = dashboard.get_time_until_reset()
        result_hours = int(result.split("h")[0])
        # Allow 1 minute tolerance for test execution time
        assert abs(result_hours - expected_hours) <= 1


class TestCreateQuotaDashboard:
    """Tests for create_quota_dashboard()."""

    def test_returns_panel(self):
        """Returns a Rich Panel."""
        result = dashboard.create_quota_dashboard(
            project_name="test",
            quota_group="personal",
            used=1000,
            limit=10000,
        )
        assert isinstance(result, Panel)

    def test_panel_contains_project_name(self):
        """Panel content includes project name."""
        result = dashboard.create_quota_dashboard(
            project_name="my-project",
            quota_group="work",
            used=500,
            limit=10000,
        )
        # Render to string to check content
        console = Console(file=StringIO(), force_terminal=True)
        console.print(result)
        output = console.file.getvalue()
        assert "my-project" in output

    def test_green_status_under_80_percent(self):
        """Status is green when usage < 80%."""
        result = dashboard.create_quota_dashboard(
            project_name="test",
            quota_group="personal",
            used=7000,  # 70%
            limit=10000,
        )
        console = Console(file=StringIO(), force_terminal=True)
        console.print(result)
        output = console.file.getvalue()
        assert "ACTIVE" in output

    def test_yellow_status_80_to_95_percent(self):
        """Status is yellow when 80% <= usage < 95%."""
        result = dashboard.create_quota_dashboard(
            project_name="test",
            quota_group="personal",
            used=8500,  # 85%
            limit=10000,
        )
        console = Console(file=StringIO(), force_terminal=True)
        console.print(result)
        output = console.file.getvalue()
        assert "WARNING" in output

    def test_red_status_at_95_percent(self):
        """Status is red when usage >= 95%."""
        result = dashboard.create_quota_dashboard(
            project_name="test",
            quota_group="personal",
            used=9600,  # 96%
            limit=10000,
        )
        console = Console(file=StringIO(), force_terminal=True)
        console.print(result)
        output = console.file.getvalue()
        assert "CRITICAL" in output

    def test_shows_remaining_capacity(self):
        """Shows remaining playlist creates and video operations."""
        result = dashboard.create_quota_dashboard(
            project_name="test",
            quota_group="personal",
            used=5000,
            limit=10000,
        )
        console = Console(file=StringIO(), force_terminal=True)
        console.print(result)
        output = console.file.getvalue()
        # 5000 remaining / 50 = 100 operations
        assert "100 playlist creates" in output
        assert "100 video operations" in output

    def test_quota_exhausted_message(self):
        """Shows exhausted message when remaining is 0 or negative."""
        result = dashboard.create_quota_dashboard(
            project_name="test",
            quota_group="personal",
            used=10000,
            limit=10000,
        )
        console = Console(file=StringIO(), force_terminal=True)
        console.print(result)
        output = console.file.getvalue()
        assert "exhausted" in output.lower()

    def test_handles_zero_limit(self):
        """Handles edge case of zero limit without division error."""
        # Should not raise ZeroDivisionError
        result = dashboard.create_quota_dashboard(
            project_name="test",
            quota_group="personal",
            used=0,
            limit=0,
        )
        assert isinstance(result, Panel)

    def test_shows_percentage(self):
        """Shows usage percentage in output."""
        result = dashboard.create_quota_dashboard(
            project_name="test",
            quota_group="personal",
            used=3000,
            limit=10000,
        )
        console = Console(file=StringIO(), force_terminal=True)
        console.print(result)
        output = console.file.getvalue()
        assert "30.0%" in output


class TestCreateOperationsTable:
    """Tests for create_operations_table()."""

    def test_returns_table(self):
        """Returns a Rich Table."""
        result = dashboard.create_operations_table({})
        assert isinstance(result, Table)

    def test_table_has_correct_columns(self):
        """Table has Operation, Count, Units, Note columns."""
        result = dashboard.create_operations_table({})
        column_names = [col.header for col in result.columns]
        assert "Operation" in column_names
        assert "Count" in column_names
        assert "Units" in column_names
        assert "Note" in column_names

    def test_adds_rows_for_operations(self):
        """Adds a row for each operation."""
        operations = {
            "Playlist Create": (5, 250),
            "Video Add": (50, 2500),
        }
        result = dashboard.create_operations_table(operations)
        assert result.row_count == 2

    def test_free_note_for_ytdlp_reads(self):
        """Shows FREE note for yt-dlp read operations."""
        operations = {
            "Read (yt-dlp)": (100, 0),
        }
        result = dashboard.create_operations_table(operations)
        console = Console(file=StringIO(), force_terminal=True)
        console.print(result)
        output = console.file.getvalue()
        assert "FREE" in output
