"""ytrix CLI - YouTube playlist management."""
# this_file: ytrix/__main__.py

import sys

import fire

from ytrix.cli.batch import BatchCLI
from ytrix.cli.copying import CopyingCLI
from ytrix.cli.gcp import GcpCLI
from ytrix.cli.general import GeneralCLI
from ytrix.cli.listing import ListingCLI
from ytrix.cli.projects import ProjectsCLI
from ytrix.cli.transcripts import TranscriptsCLI
from ytrix.cli.yaml_sync import YamlSyncCLI


class YtrixCLI(
    GeneralCLI, ProjectsCLI, GcpCLI, BatchCLI, ListingCLI, CopyingCLI, YamlSyncCLI, TranscriptsCLI
):
    """YouTube playlist management CLI.

    Examples:
        ytrix plist2mlist "https://youtube.com/playlist?list=PLxxx"
        ytrix --verbose mlists2yaml --details
        ytrix --json-output plist2mlist PLxxx
        ytrix --throttle 500 plists2mlists playlists.txt  # Slower API calls
        ytrix --project backup plist2mlist PLxxx  # Use specific project
        ytrix --quiet plists2mlists playlists.txt  # Suppress non-essential output
    """


BOOLEAN_FLAGS = ("--verbose", "--json-output", "--json_output", "--quiet")


def _is_command(arg: str) -> bool:
    return not arg.startswith("-") and callable(getattr(YtrixCLI, arg.replace("-", "_"), None))


def _bind_boolean_flags(args: list[str]) -> list[str]:
    """Stop Fire from reading the command as the value of the global flag before it.

    Without this, ``ytrix --json-output ls`` means ``json_output="ls"`` and no command.
    """
    return [
        f"{arg}=True" if arg in BOOLEAN_FLAGS and _is_command(following) else arg
        for arg, following in zip(args, [*args[1:], "-"], strict=True)
    ]


def main() -> None:
    """CLI entry point."""
    fire.Fire(
        YtrixCLI,
        command=_bind_boolean_flags(sys.argv[1:]),
        # Dict results only occur in JSON mode, where the command has already printed them
        serialize=lambda result: None if isinstance(result, dict) else result,
    )


if __name__ == "__main__":
    main()
