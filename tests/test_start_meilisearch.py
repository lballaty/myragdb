# File: /Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/tests/test_start_meilisearch.py
# Description: Ensure the Meilisearch startup script never prints its master key
# Author: Libor Ballaty <libor@arionetworks.com>
# Created: 2026-11-29

from __future__ import annotations

import os
import subprocess
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "start_meilisearch.sh"


def _fake_command(directory: Path, name: str, body: str) -> None:
    command = directory / name
    command.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    command.chmod(0o755)


def test_start_meilisearch_does_not_print_master_key(tmp_path: Path) -> None:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    _fake_command(fake_bin, "lsof", "exit 1")
    _fake_command(fake_bin, "mkdir", "exit 0")
    _fake_command(fake_bin, "meilisearch", "exit 0")
    _fake_command(fake_bin, "sleep", "exit 0")
    _fake_command(fake_bin, "curl", "exit 0")

    sentinel = "test-meilisearch-master-key-must-not-appear"
    env = os.environ.copy()
    env["MEILISEARCH_MASTER_KEY"] = sentinel
    env["PATH"] = os.pathsep.join((str(fake_bin), env.get("PATH", "")))

    result = subprocess.run(
        ["bash", str(SCRIPT)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )

    combined_output = result.stdout + result.stderr
    assert result.returncode == 0, combined_output
    assert sentinel not in combined_output
    assert "Master Key:" in result.stdout
    assert "configured" in result.stdout
