"""Shared fixtures for CLI commands."""
# this_file: tests/cli_fixtures.py

import pytest

from ytrix.__main__ import YtrixCLI
from ytrix.config import Config, OAuthConfig


@pytest.fixture
def mock_config() -> Config:
    return Config(
        channel_id="UCtest123",
        oauth=OAuthConfig(client_id="test-id", client_secret="test-secret"),
    )


@pytest.fixture
def cli() -> YtrixCLI:
    return YtrixCLI(throttle=0)


@pytest.fixture
def cli_json() -> YtrixCLI:
    return YtrixCLI(throttle=0, json_output=True)
