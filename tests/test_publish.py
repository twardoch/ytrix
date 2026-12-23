"""Offline release checks with a local upstream."""
# this_file: tests/test_publish.py

import os
import subprocess
from pathlib import Path
from shutil import copy


def test_publish_tags_only_clean_tested_upstream(tmp_path: Path) -> None:
    repo = tmp_path / "checkout"
    repo.mkdir()
    copy(Path(__file__).parents[1] / "publish.sh", repo)
    env = {
        "HOME": str(tmp_path),
        "GIT_ALLOW_PROTOCOL": "file",
        "GIT_CONFIG_NOSYSTEM": "1",
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
    }

    def git(*args: str) -> str:
        return subprocess.check_output(["git", *args], cwd=repo, env=env, text=True).strip()

    def publish() -> int:
        return subprocess.run(["bash", "publish.sh"], cwd=repo, env=env, check=False).returncode

    for path, body in (
        (
            repo / "test.sh",
            'git rev-parse HEAD > "$HOME/tested"\nif [[ -n "${DIRTY:-}" ]]; then touch dirty; fi',
        ),
        (
            tmp_path / "uvx",
            """
            [[ "$*" == "gitnextver@1.0.6 . --commit=False --pull=False --push=False" ]] || exit 3
            tag=v1.0.8
            if git tag --list v1.0.8 | grep -q .; then tag=v1.0.9; fi
            git tag "$tag" "${TARGET:-HEAD}"
            echo "$tag"
        """,
        ),
        (tmp_path / "uv", '[[ "$1" == build ]] && exit 42'),
    ):
        path.write_text(f"#!/bin/bash\nset -eu\n{body}\n")
        path.chmod(0o700)

    git("init", "-b", "main")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.invalid")
    git("init", "--bare", "../origin")
    git("remote", "add", "origin", "../origin")
    git("add", ".")
    git("commit", "-m", "initial")
    git("push", "-u", "origin", "main")
    git("commit", "--allow-empty", "-m", "next")
    assert publish() != 0
    git("push", "origin", "main")
    (repo / "dirty").touch()
    assert publish() != 0
    assert not (tmp_path / "tested").exists()
    (repo / "dirty").unlink()

    env["DIRTY"] = "1"
    assert publish() == 1
    assert not git("tag")
    (repo / "dirty").unlink()
    del env["DIRTY"]

    env["TARGET"] = "HEAD^"
    assert publish() == 1
    git("tag", "-d", "v1.0.8")
    del env["TARGET"]
    assert publish() == 42  # Reached the build.
    assert git("rev-parse", "v1.0.8") == (tmp_path / "tested").read_text().strip()
    git("tag", "v2.0.0-rc1")
    assert publish() == 42
    assert git("tag", "--list", "v1.*") == "v1.0.8"
