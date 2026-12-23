"""ytrix CLI - YouTube playlist management."""
# this_file: ytrix/__main__.py

import re
import sys
from inspect import getmembers, isfunction

import fire
from fire import core, decorators, inspectutils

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


# Fire has no public way to check arguments before it runs a command, so this uses its
# internals; pyproject.toml limits the Fire version for that reason.
def _boolean(value: str) -> bool:
    if value.lower() not in ("true", "false", "0", "1"):
        print("Expected a boolean value (true, false, 0 or 1)", file=sys.stderr)
        raise SystemExit(2)
    return value.lower() in ("true", "1")


def _optional_boolean(value: str) -> bool | None:
    return None if value == "None" else _boolean(value)


def _text(value: str) -> str | None:
    return None if value == "None" else value


# A selector named None must never fall back to the default account.
_selectors = {"project", "quota_group", "name", "project_id", "source_project", "user", "url_or_id"}
_commands = {name: fn for name, fn in getmembers(YtrixCLI, isfunction) if not name.startswith("_")}
_parsers = {str: _text, str | None: _text, bool: _boolean, bool | None: _optional_boolean}
_specs = {}
for _name, _fn in {"": YtrixCLI, **_commands}.items():
    _spec = inspectutils.GetFullArgSpec(_fn)
    _spec.args = [k for k in _spec.args if k != "self"]
    _specs[_name] = _spec
    decorators.SetParseFns(
        **{
            key: str if key in _selectors else _parsers[t]
            for key, t in _spec.annotations.items()
            if t in _parsers
        }
    )(_fn)


def _boolean_option(flag: str, command: str) -> bool:
    """Resolve short options on the constructor before trying the command."""
    for spec in (_specs[""], _specs[command]):
        keywords, _, _ = core._ParseKeywordArgs([flag + "="], spec)
        if keywords:
            return spec.annotations[next(iter(keywords))] in (bool, bool | None)
    return False


def _command(args: list[str]) -> str:
    for i, arg in enumerate(args):
        name = arg.replace("-", "_")
        if name not in _commands:
            continue
        prev = args[i - 1] if i else ""
        if core._IsFlag(prev) and "=" not in prev and not prev.lstrip("-").startswith("no"):
            try:
                if not _boolean_option(prev, name):
                    continue
            except core.FireError:
                # A short option ambiguous here may take this token as a value.
                continue
        return arg
    return ""


def _validate(args: list[str], command: str) -> None:
    for i, arg in enumerate(args):
        if not core._IsFlag(arg) or "=" in arg:
            continue
        name = arg.lstrip("-").replace("-", "_")
        following = args[i + 1] if i + 1 < len(args) else None
        if name.startswith("no"):
            key = name[2:].removeprefix("_")
            if (_specs[""].annotations | _specs[command].annotations).get(key) not in (
                bool,
                bool | None,
            ):
                raise core.FireError(f"Unknown flag: {arg}")
            args[i] = f"--{key}=False"
        elif following is None or core._IsFlag(following):
            if not _boolean_option(arg, command):
                raise core.FireError(f"Unknown flag or missing value: {arg}")
        elif following.replace("-", "_") == command and _boolean_option(arg, command):
            args[i] = f"{arg}=True"

    _, flags, positional = core._ParseKeywordArgs(args, _specs[""])
    spec = _specs[command]
    used, unused, _ = core._ParseKeywordArgs(flags, spec)
    if unused:
        raise core.FireError(f"Unknown flag: {unused[0]}")
    capacity = 1 + len(set(spec.args) - used.keys()) if command else 0
    if len(positional) > capacity:
        raise core.FireError("Unexpected positional argument")


def _bind_boolean_flags(args: list[str]) -> list[str]:
    """Reject unconsumed arguments before Fire can call a mutating command."""
    bound, fire_args = fire.parser.SeparateFlagArgs(args)
    # Reserve -r for resume so a short flag cannot authorise an uncertain retry.
    bound = [re.sub(r"^--?r(?==|$)", "--resume", arg) for arg in bound]
    parser = fire.parser.CreateParser()
    parser.allow_abbrev = False
    options = parser.parse_args(fire_args)
    if "-" in args or options.separator != "-":
        parser.error("Command separators are not supported")
    try:
        command = _command(bound)
        if options.help or "--help" in bound or "-h" in bound:
            return [command, "--help"] if command else ["--help"]
        _validate(bound, command.replace("-", "_"))
    except core.FireError as exc:
        parser.error(str(exc))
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
