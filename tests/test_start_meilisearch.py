# File: /Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/tests/test_start_meilisearch.py
# Description: Ensure MyRAGDB startup scripts read the Keychain key without exposing it in arguments or output
# Author: Libor Ballaty <libor@arionetworks.com>
# Created: 2026-11-29

from __future__ import annotations

import os
import subprocess
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "start_meilisearch.sh"
REPO = Path(__file__).resolve().parents[1]


def _fake_command(directory: Path, name: str, body: str) -> None:
    command = directory / name
    command.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    command.chmod(0o755)


def test_start_meilisearch_passes_key_only_through_environment(tmp_path: Path) -> None:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    key_file = tmp_path / "received-key"
    args_file = tmp_path / "meilisearch-args"
    _fake_command(fake_bin, "security", 'printf "%s" "$TEST_KEYCHAIN_KEY"')
    _fake_command(fake_bin, "lsof", "exit 1")
    _fake_command(fake_bin, "mkdir", "exit 0")
    _fake_command(fake_bin, "meilisearch", 'printf "%s" "$MEILI_MASTER_KEY" > "$TEST_KEY_FILE"; printf "%s\\n" "$@" > "$TEST_ARGS_FILE"; exit 0')
    _fake_command(fake_bin, "sleep", "exit 0")
    _fake_command(fake_bin, "curl", "exit 0")

    sentinel = "test-keychain-secret-sentinel"
    env = os.environ.copy()
    env["TEST_KEYCHAIN_KEY"] = sentinel
    env["TEST_KEY_FILE"] = str(key_file)
    env["TEST_ARGS_FILE"] = str(args_file)
    env["MYRAGDB_MEILISEARCH_LOG"] = str(tmp_path / "meilisearch.log")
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
    assert key_file.read_text(encoding="utf-8") == sentinel
    assert sentinel not in args_file.read_text(encoding="utf-8")
    assert "Master Key:" in result.stdout
    assert "configured" in result.stdout


def test_main_startup_uses_keychain_and_does_not_print_key(tmp_path: Path) -> None:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    key_file = tmp_path / "api-key"
    args_file = tmp_path / "api-args"
    _fake_command(fake_bin, "security", 'printf "%s" "$TEST_KEYCHAIN_KEY"')
    _fake_command(fake_bin, "lsof", 'if [ "$2" = ":7700" ]; then exit 1; else exit 0; fi')
    _fake_command(fake_bin, "open", "exit 0")
    _fake_command(fake_bin, "curl", "exit 0")
    _fake_command(fake_bin, "sleep", "exit 0")
    meili_key_file = tmp_path / "main-meili-key"
    meili_args_file = tmp_path / "main-meili-args"
    _fake_command(
        fake_bin,
        "meilisearch",
        'printf "%s" "$MEILI_MASTER_KEY" > "$TEST_MEILI_KEY_FILE"; printf "%s\\n" "$@" > "$TEST_MEILI_ARGS_FILE"; exit 0',
    )
    _fake_command(
        fake_bin,
        "python",
        'if [ "$2" = "myragdb.api.server" ]; then printf "%s" "$MEILISEARCH_MASTER_KEY" > "$TEST_API_KEY_FILE"; printf "%s\\n" "$@" > "$TEST_API_ARGS_FILE"; fi; exit 0',
    )

    script_root = tmp_path / "repo"
    (script_root / "scripts").mkdir(parents=True)
    (script_root / "venv" / "bin").mkdir(parents=True)
    (script_root / "venv" / "bin" / "activate").write_text("", encoding="utf-8")
    (script_root / "data" / "indexes").mkdir(parents=True)
    (script_root / "start.sh").write_bytes((REPO / "start.sh").read_bytes())
    (script_root / "scripts" / "meilisearch_keychain.sh").write_bytes(
        (REPO / "scripts" / "meilisearch_keychain.sh").read_bytes()
    )

    sentinel = "test-keychain-secret-sentinel"
    env = os.environ.copy()
    env["TEST_KEYCHAIN_KEY"] = sentinel
    env["TEST_API_KEY_FILE"] = str(key_file)
    env["TEST_API_ARGS_FILE"] = str(args_file)
    env["TEST_MEILI_KEY_FILE"] = str(meili_key_file)
    env["TEST_MEILI_ARGS_FILE"] = str(meili_args_file)
    env["MYRAGDB_MEILISEARCH_LOG"] = str(tmp_path / "meilisearch.log")
    env["MYRAGDB_SERVER_LOG"] = str(tmp_path / "server.log")
    env["MYRAGDB_MCP_LOG"] = str(tmp_path / "mcp.log")
    env["PATH"] = os.pathsep.join((str(fake_bin), env.get("PATH", "")))
    result = subprocess.run(
        ["bash", str(script_root / "start.sh")],
        cwd=script_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )

    combined_output = result.stdout + result.stderr
    assert result.returncode == 0, combined_output
    assert sentinel not in combined_output
    assert meili_key_file.read_text(encoding="utf-8") == sentinel
    assert sentinel not in meili_args_file.read_text(encoding="utf-8")
    assert key_file.read_text(encoding="utf-8") == sentinel
    assert sentinel not in args_file.read_text(encoding="utf-8")
