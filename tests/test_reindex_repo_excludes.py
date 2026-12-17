# File: /Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/tests/test_reindex_repo_excludes.py
# Description: The native reindex script honors each repository's own exclude patterns (same rule as the watcher).
# Author: Libor Ballaty <libor@arionetworks.com>, with Claude Opus 5.5 (myragdb-lead-05a8ae)
# Created: 2026-12-17

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "reindex_meilisearch_hybrid.py"


def _load_reindex_module():
    spec = importlib.util.spec_from_file_location("reindex_meilisearch_hybrid", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_repo_exclude_patterns_skip_matching_directories(tmp_path):
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "mine.md").write_text("# my own notes\n")
    (tmp_path / "references" / "thirdparty").mkdir(parents=True)
    (tmp_path / "references" / "thirdparty" / "copied.md").write_text("# copied docs\n")
    repo = {
        "name": "test-repo-reindex-excludes",
        "path": str(tmp_path),
        "enabled": True,
        "file_patterns": {"exclude": ["references/**", "**/node_modules/**"]},
    }
    docs = _load_reindex_module().iter_repo_documents([repo])
    paths = [d["file_path"] for d in docs]
    assert any(p.endswith("notes/mine.md") for p in paths)
    assert not any("/references/" in p for p in paths), paths
