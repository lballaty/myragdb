# File: tests/test_meilisearch_start_command.py
# Description: Ensure API-managed Meilisearch starts pass the key through environment only.
# Author: Libor Ballaty <libor@arionetworks.com>
# Created: 2026-11-30

from __future__ import annotations

import asyncio
from pathlib import Path

from myragdb.api.routes import meilisearch
from myragdb.api.models import MeilisearchStartRequest


def test_api_meilisearch_start_passes_key_only_through_environment(
    tmp_path: Path, monkeypatch
) -> None:
    sentinel = "test-keychain-secret-sentinel"
    captured: dict[str, object] = {}

    class FakeProcess:
        pid = 54321

    def fake_popen(args, **kwargs):
        captured["args"] = args
        captured.update(kwargs)
        return FakeProcess()

    monkeypatch.setattr(meilisearch, "is_meilisearch_running", lambda: False)
    monkeypatch.setattr(meilisearch, "get_meilisearch_master_key", lambda: sentinel)
    monkeypatch.setattr(meilisearch.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(meilisearch, "MEILISEARCH_DATA_DIR", tmp_path / "meilisearch")
    monkeypatch.setattr(meilisearch, "MEILISEARCH_PID_FILE", tmp_path / "meilisearch.pid")
    monkeypatch.setattr(meilisearch, "MEILISEARCH_LOG_FILE", tmp_path / "meilisearch.log")

    asyncio.run(meilisearch.start_meilisearch(MeilisearchStartRequest(wait_for_ready=False)))

    args = captured["args"]
    assert isinstance(args, list)
    assert "--master-key" not in args
    assert sentinel not in args
    process_env = captured["env"]
    assert isinstance(process_env, dict)
    assert process_env["MEILI_MASTER_KEY"] == sentinel
