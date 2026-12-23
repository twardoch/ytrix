"""Check binding through Fire without executing playlist commands."""
# this_file: tests/test_cli_binding.py

import sys
from functools import wraps
from inspect import signature
from typing import Any

import pytest

from ytrix.__main__ import YtrixCLI, main


def record_call(monkeypatch: pytest.MonkeyPatch, command: str) -> dict[str, Any]:
    bound: dict[str, Any] = {}

    def record(name: str) -> None:
        method = getattr(YtrixCLI, name)

        @wraps(method)
        def capture(*args: Any, **kwargs: Any) -> None:
            values = signature(method).bind(*args, **kwargs).arguments
            values.pop("self")
            bound.update(values)
            bound[name] = True

        monkeypatch.setattr(YtrixCLI, name, capture)

    record("__init__")
    record(command)
    return bound


@pytest.mark.parametrize(
    ("argv", "command", "expected"),
    [
        ("--user @channel ls", "ls", {"user": "@channel"}),
        ("--count=True ls", "ls", {"count": True}),
        (
            "--dry-run True plist2mlist PLabc",
            "plist2mlist",
            {"dry_run": True, "url_or_id": "PLabc"},
        ),
        (
            "-o output.yaml mlist2yaml PLa",
            "mlist2yaml",
            {"output": "output.yaml", "url_or_id": "PLa"},
        ),
        ("plist2mlist PLabc -t 300", "plist2mlist", {"throttle": 300, "title": None}),
        ("plist2info PLabc -v", "plist2info", {"verbose": True, "video": False}),
        ("--project ls ls", "ls", {"project": "ls"}),
        ("--user help ls", "ls", {"user": "help"}),
        ("--noquiet ls", "ls", {"quiet": False}),
        ("--nodedup plist2mlist PLabc", "plist2mlist", {"dedup": False}),
        ("plists2mlists file --retry-uncertain", "plists2mlists", {"retry_uncertain": True}),
        ("plists2mlists list -r", "plists2mlists", {"resume": True}),
        ("plists2mlists list --r=True", "plists2mlists", {"resume": True}),
        ("-r True plists2mlists list", "plists2mlists", {"resume": True}),
        ("-u ls plist2mlist --dry-run", "plist2mlist", {"url_or_id": "ls", "dry_run": True}),
        ("-u ls mlist2yaml", "mlist2yaml", {"url_or_id": "ls"}),
        ("-u ls plist2info", "plist2info", {"url_or_id": "ls"}),
        ("--count ls", "ls", {"count": True}),
        ("--dry-run plist2mlist PLabc", "plist2mlist", {"dry_run": True}),
        ("--project 0 ls", "ls", {"project": "0"}),
        ("ls --project=0", "ls", {"project": "0"}),
        ("--project False ls", "ls", {"project": "False"}),
        ("--project=None ls", "ls", {"project": "None"}),
        ("projects_auth None", "projects_auth", {"name": "None"}),
        ("--quota-group=None ls", "ls", {"quota_group": "None"}),
        ("--quota-group True ls", "ls", {"quota_group": "True"}),
        ("ls --user 1e5", "ls", {"user": "1e5"}),
        ("plist2mlist 123 --title=False", "plist2mlist", {"url_or_id": "123", "title": "False"}),
        (
            "plist2mlist PLabc False True None private",
            "plist2mlist",
            {"title": None, "privacy": "private"},
        ),
        (
            "plists2mlist file None False unlisted",
            "plists2mlist",
            {"title": None, "privacy": "unlisted"},
        ),
        ("plist2mlist None --title=None", "plist2mlist", {"url_or_id": "None", "title": None}),
        ("plist2mlist PLabc False True title None", "plist2mlist", {"privacy": None}),
        ("plists2info file --parallel=None", "plists2info", {"parallel": None}),
        ("plists2info file --parallel=false", "plists2info", {"parallel": False}),
        (
            "plist2info PLabc None 1 None",
            "plist2info",
            {"output": None, "max_languages": 1, "langs": None},
        ),
        ("mlist2yaml PLabc --output=None", "mlist2yaml", {"output": None}),
        ("mlist2yaml 1e5 -o 0", "mlist2yaml", {"url_or_id": "1e5", "output": "0"}),
        ("yaml2mlists 1e4 --dry-run", "yaml2mlists", {"file_path": "1e4", "dry_run": True}),
    ],
)
def test_bound_arguments(
    argv: str, command: str, expected: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    bound = record_call(monkeypatch, command)
    monkeypatch.setattr(sys, "argv", ["ytrix", *argv.split()])
    main()
    assert bound[command]
    assert {name: bound[name] for name in expected} == expected


@pytest.mark.parametrize(
    "argv",
    [
        "--json-output yaml2mlists edits.yaml - --dry-run",
        "yaml2mlists edits.yaml split --dry-run -- --separator split",
        "--json-output yaml2mlists edits.yaml --no-quiet --dry-run -- --separator=--quiet=False",
        "yaml2mlists edits.yaml --dry-run extra surplus",
        "yaml2mlists edits.yaml --dry-run=True extra",
        "yaml2mlists edits.yaml junk",
        "yaml2mlists edits.yaml --dry-run=garbage",
        "yaml2mlists edits.yaml -q",
        "yaml2mlists edits.yaml --ignored=True",
        "yaml2mlists edits.yaml --project",
        "yaml2mlists edits.yaml --quota-group --dry-run",
        "yaml2mlists edits.yaml --dry-run --unknown",
    ],
)
def test_invalid_argv_stops_before_writes(argv: str, monkeypatch: pytest.MonkeyPatch) -> None:
    bound = record_call(monkeypatch, "yaml2mlists")
    monkeypatch.setattr(sys, "argv", ["ytrix", *argv.split()])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2
    assert "yaml2mlists" not in bound


@pytest.mark.parametrize("value", ["false", "true", "0", "1", "garbage"])
def test_explicit_retry_needs_boolean(value: str, monkeypatch: pytest.MonkeyPatch) -> None:
    bound = record_call(monkeypatch, "plists2mlists")
    monkeypatch.setattr(
        sys, "argv", ["ytrix", "plists2mlists", "file", f"--retry-uncertain={value}"]
    )
    if value == "garbage":
        with pytest.raises(SystemExit) as exc:
            main()
        assert exc.value.code == 2
        assert "plists2mlists" not in bound
    else:
        main()
        assert bound["retry_uncertain"] is (value in ("true", "1"))


def test_no_positional_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    bound = record_call(monkeypatch, "plists2mlists")
    monkeypatch.setattr(sys, "argv", ["ytrix", "plists2mlists", "file", "False", "True", "True"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2
    assert "plists2mlists" not in bound
