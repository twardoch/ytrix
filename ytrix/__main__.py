"""ytrix CLI - YouTube playlist management."""
# this_file: ytrix/__main__.py

import re
import sys
from inspect import signature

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


def _is_command(arg: str) -> bool:
    return arg[:1].isalpha() and callable(getattr(YtrixCLI, arg.replace("-", "_"), None))


def _bind_boolean_flags(args: list[str]) -> list[str]:
    """Bind negations and reject unused flags before Fire can call a mutating command."""
    bound, fire_args = fire.parser.SeparateFlagArgs(args.copy())
    parser = fire.parser.CreateParser()
    parser.allow_abbrev = False
    options = parser.parse_args(fire_args)
    params = dict(signature(YtrixCLI).parameters)
    command = ""
    value_index = -1
    for i, arg in enumerate(bound):
        if arg in ("--help", "-h"):
            return [command, "--help"] if command else ["--help"]
        if not re.match(r"^-(?:-|[a-zA-Z])", arg):
            if not command and i != value_index and _is_command(arg):
                command = arg
                params.update(signature(getattr(YtrixCLI, arg.replace("-", "_"))).parameters)
                params.pop("self")
            continue

        flag, equals, _ = arg.partition("=")
        key = flag.lstrip("-").replace("-", "_")
        if len(key) == 1:
            matches = [name for name in params if name.startswith(key)]
            if len(matches) == 1:
                key = matches[0]
        if key.startswith("no") and not equals:
            name = key[2:].removeprefix("_")
            if name in params and params[name].annotation in (bool, bool | None):
                bound[i] = f"--{name}=False"
                continue
        if key not in params:
            print(f"Unknown or ambiguous flag: {flag}", file=sys.stderr)
            raise SystemExit(2)
        if not equals and i + 1 < len(bound):
            if params[key].annotation is bool and _is_command(bound[i + 1]):
                bound[i] = f"{arg}=True"
            else:
                value_index = i + 1

    if options.help and command:
        return [command, "--help"]
    return [*bound, "--", *fire_args] if fire_args else bound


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
